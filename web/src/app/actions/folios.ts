"use server";

import { refresh } from "next/cache";
import { unstable_rethrow } from "next/navigation";
import { z } from "zod";

import { requireSession } from "@/lib/auth";
import {
  chargeInputSchema,
  paymentInputSchema,
  splitInputSchema,
  voidInputSchema,
  type BillToPartner,
  type ChargeInput,
  type PaymentInput,
  type PaymentMethodOption,
  type ReservationFolios,
  type Service,
  type SplitInput,
} from "@/lib/folio-schemas";
import {
  addCharge,
  createFolio,
  getPaymentMethods,
  getReservationFolios,
  getServices,
  invoiceFolio,
  refundPayment,
  routeRoomCharges,
  searchBillTo,
  splitLine,
  takePayment,
  transferLines,
  voidLine,
} from "@/lib/hotel-api";
import { OdooError } from "@/lib/odoo";
import { canManage } from "@/lib/roles";

type Result<T = undefined> = { ok: true; data: T } | { ok: false; error: string };

const idSchema = z.number().int().positive();
const done = { ok: true as const, data: undefined };

function failure(error: unknown): { ok: false; error: string } {
  unstable_rethrow(error); // redirect("/login") on an expired session, and Next.js internals
  if (error instanceof OdooError) {
    // 409 folio_unsettled and 422 carry Odoo's own explanation (amount to pay, invoiced folio...).
    if (error.status === 400 || error.status === 409 || error.status === 422) return { ok: false, error: error.message };
    if (error.status === 403) return { ok: false, error: "You are not allowed to do this. Ask a manager." };
    if (error.status === 404) return { ok: false, error: "This folio or charge no longer exists." };
  }
  console.error(error);
  return { ok: false, error: "The hotel server is not responding. Try again in a moment." };
}

function invalid(error: z.ZodError): { ok: false; error: string } {
  return { ok: false, error: error.issues[0]?.message ?? "Check the form." };
}

function ids(...values: unknown[]): boolean {
  return values.every((value) => idSchema.safeParse(value).success);
}

/** Manager-only actions answer early for other roles (Odoo refuses them anyway). */
async function managerOnly(): Promise<{ ok: false; error: string } | null> {
  const { session } = await requireSession();
  return canManage(session.user.roles ?? []) ? null : { ok: false, error: "Only a manager can do this." };
}

export type FolioData = {
  folios: ReservationFolios;
  paymentMethods: PaymentMethodOption[];
  services: Service[];
};

/** A stay's folios (balances due at a check-out today included), payment methods and services. */
export async function loadFolios(reservationId: number): Promise<Result<FolioData>> {
  if (!ids(reservationId)) return { ok: false, error: "Unknown reservation." };
  try {
    const [folios, paymentMethods, services] = await Promise.all([
      getReservationFolios(reservationId),
      getPaymentMethods(),
      getServices(),
    ]);
    return { ok: true, data: { folios, paymentMethods, services } };
  } catch (error) {
    return failure(error);
  }
}

export async function takePaymentAction(folioId: number, input: PaymentInput): Promise<Result> {
  if (!ids(folioId)) return { ok: false, error: "Unknown folio." };
  const parsed = paymentInputSchema.safeParse(input);
  if (!parsed.success) return invalid(parsed.error);
  const { reference, ...rest } = parsed.data;
  try {
    await takePayment(folioId, { ...rest, ...(reference ? { reference } : {}) });
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}

export async function refundAction(folioId: number, input: PaymentInput): Promise<Result> {
  if (!ids(folioId)) return { ok: false, error: "Unknown folio." };
  const denied = await managerOnly();
  if (denied) return denied;
  const parsed = paymentInputSchema.safeParse(input);
  if (!parsed.success) return invalid(parsed.error);
  const { reference, ...rest } = parsed.data;
  try {
    await refundPayment(folioId, { ...rest, ...(reference ? { reference } : {}) });
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}

export async function addChargeAction(folioId: number, input: ChargeInput): Promise<Result> {
  if (!ids(folioId)) return { ok: false, error: "Unknown folio." };
  const parsed = chargeInputSchema.safeParse(input);
  if (!parsed.success) return invalid(parsed.error);
  const { description, ...rest } = parsed.data;
  try {
    await addCharge(folioId, { ...rest, ...(description ? { description } : {}) });
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}

export async function transferAction(folioId: number, lineIds: number[], targetFolioId: number): Promise<Result> {
  if (!ids(folioId, targetFolioId) || !lineIds.length || !ids(...lineIds)) return { ok: false, error: "Choose charges and a folio." };
  try {
    await transferLines(folioId, lineIds, targetFolioId);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}

export async function splitAction(lineId: number, input: SplitInput): Promise<Result> {
  if (!ids(lineId)) return { ok: false, error: "Unknown charge." };
  const parsed = splitInputSchema.safeParse(input);
  if (!parsed.success) return invalid(parsed.error);
  try {
    await splitLine(lineId, parsed.data);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}

export async function voidAction(lineId: number, reason: string): Promise<Result> {
  if (!ids(lineId)) return { ok: false, error: "Unknown charge." };
  const denied = await managerOnly();
  if (denied) return denied;
  const parsed = voidInputSchema.safeParse({ reason });
  if (!parsed.success) return invalid(parsed.error);
  try {
    await voidLine(lineId, parsed.data.reason);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}

export async function findBillTo(q: string): Promise<Result<BillToPartner[]>> {
  try {
    return { ok: true, data: await searchBillTo(q.trim().slice(0, 100)) };
  } catch (error) {
    return failure(error);
  }
}

/** Folio B: bill this stay to a company; `roomCharges` sends the room nights (from now on) to it. */
export async function billToCompanyAction(reservationId: number, partnerId: number, roomCharges: boolean): Promise<Result> {
  if (!ids(reservationId, partnerId)) return { ok: false, error: "Choose a company." };
  try {
    await createFolio({ reservation_id: reservationId, partner_id: partnerId, route_room_charges: roomCharges });
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}

export async function routeRoomChargesAction(reservationId: number, folioId: number): Promise<Result> {
  if (!ids(reservationId, folioId)) return { ok: false, error: "Choose a folio." };
  try {
    await routeRoomCharges(reservationId, folioId);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}

export async function createMasterFolioAction(propertyId: number, partnerId: number, note: string): Promise<Result> {
  if (!ids(propertyId, partnerId)) return { ok: false, error: "Choose a company." };
  const denied = await managerOnly();
  if (denied) return denied;
  try {
    await createFolio({ property_id: propertyId, partner_id: partnerId, ...(note.trim() ? { note: note.trim().slice(0, 200) } : {}) });
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}

export async function invoiceMasterAction(folioId: number): Promise<Result> {
  if (!ids(folioId)) return { ok: false, error: "Unknown folio." };
  const denied = await managerOnly();
  if (denied) return denied;
  try {
    await invoiceFolio(folioId);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return done;
}
