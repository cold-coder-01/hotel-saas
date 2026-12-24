"use server";

import { refresh } from "next/cache";
import { unstable_rethrow } from "next/navigation";
import { z } from "zod";

import { updateRoom } from "@/lib/hotel-api";
import { OdooError } from "@/lib/odoo";
import { roomPatchSchema, type Room, type RoomPatch } from "@/lib/schemas";

export type RoomActionResult = { ok: true; room: Room } | { ok: false; error: string };

const roomIdSchema = z.number().int().positive();

/** Change a room's housekeeping / out-of-order state. Odoo enforces who may do what. */
export async function updateRoomState(roomId: number, patch: RoomPatch): Promise<RoomActionResult> {
  const id = roomIdSchema.safeParse(roomId);
  const values = roomPatchSchema.safeParse(patch);
  if (!id.success) return { ok: false, error: "Unknown room." };
  if (!values.success) return { ok: false, error: values.error.issues[0]?.message ?? "Invalid change." };

  try {
    const room = await updateRoom(id.data, values.data);
    refresh(); // re-render the room map and counts with the saved state
    return { ok: true, room };
  } catch (error) {
    unstable_rethrow(error); // e.g. redirect("/login") on an expired session
    return { ok: false, error: errorMessage(error) };
  }
}

function errorMessage(error: unknown): string {
  if (error instanceof OdooError) {
    if (error.status === 422) return error.message; // Odoo's own validation message
    if (error.status === 403) return "You are not allowed to change this room.";
    if (error.status === 404) return "This room no longer exists.";
  }
  return "The hotel server is not responding. Try again in a moment.";
}
