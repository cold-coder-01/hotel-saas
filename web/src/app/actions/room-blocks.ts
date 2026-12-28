"use server";

import { refresh } from "next/cache";
import { unstable_rethrow } from "next/navigation";
import { z } from "zod";

import { requireSession } from "@/lib/auth";
import { isIsoDate } from "@/lib/dates";
import { createRoomBlock, updateRoomBlock } from "@/lib/hotel-api";
import { OdooError } from "@/lib/odoo";
import { canManage } from "@/lib/roles";
import { roomBlockInputSchema, TEXT_MAX, type RoomBlockInput } from "@/lib/schemas";

type Result = { ok: true } | { ok: false; error: string };

const idSchema = z.number().int().positive();

/**
 * The out-of-order planning screen is for Owner and Manager. hotel_api also lets Housekeeping
 * manage blocks (the room panel's "out of order" switch), so the screen's rule is checked here.
 */
async function managerOnly(): Promise<Result | null> {
  const { session } = await requireSession();
  return canManage(session.user.roles ?? []) ? null : { ok: false, error: "Only managers can plan out-of-order periods." };
}

function failure(error: unknown): Result {
  unstable_rethrow(error);
  if (error instanceof OdooError) {
    // 409 room_unavailable names the reservations in the way; 400/422 carry Odoo's message.
    if ([400, 409, 422].includes(error.status)) return { ok: false, error: error.message };
    if (error.status === 403) return { ok: false, error: "You are not allowed to change out-of-order periods." };
    if (error.status === 404) return { ok: false, error: "This out-of-order period no longer exists." };
  }
  console.error(error);
  return { ok: false, error: "The hotel server is not responding. Try again in a moment." };
}

export async function createRoomBlockAction(input: RoomBlockInput): Promise<Result> {
  const denied = await managerOnly();
  if (denied) return denied;
  const parsed = roomBlockInputSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: parsed.error.issues[0]?.message ?? "Check the form." };
  try {
    await createRoomBlock(parsed.data);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return { ok: true };
}

const patchSchema = z
  .object({
    date_from: z.string().refine(isIsoDate).optional(),
    date_to: z.string().refine(isIsoDate).optional(),
    reason: z.string().trim().min(1, "Give a reason.").max(TEXT_MAX).optional(),
  })
  .strict()
  .refine((patch) => Object.keys(patch).length > 0, { message: "Nothing to change." });

/** Change dates or reason. A `date_to` on or before the start removes the block (hotel_api). */
export async function updateRoomBlockAction(id: number, patch: z.input<typeof patchSchema>): Promise<Result> {
  const denied = await managerOnly();
  if (denied) return denied;
  const parsed = patchSchema.safeParse(patch);
  if (!idSchema.safeParse(id).success) return { ok: false, error: "Unknown out-of-order period." };
  if (!parsed.success) return { ok: false, error: parsed.error.issues[0]?.message ?? "Check the form." };
  try {
    await updateRoomBlock(id, parsed.data);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return { ok: true };
}
