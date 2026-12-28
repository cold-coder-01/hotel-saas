"use server";

import { refresh } from "next/cache";
import { redirect, unstable_rethrow } from "next/navigation";
import { z } from "zod";

import { isIsoDate } from "@/lib/dates";
import {
  changeStayDates,
  createReservation,
  getAvailability,
  getCountries,
  getReservation,
  getRoomOptions,
  getReservationFolios,
  moveRoom,
  reservationAction,
  searchGuests,
  takePayment,
  type ReservationActionPath,
} from "@/lib/hotel-api";
import { OdooError } from "@/lib/odoo";
import { previewStayDates, type StayDatesPreview } from "@/lib/stay-dates";
import {
  checkInSchema,
  moveRoomSchema,
  newReservationSchema,
  stayDatesSchema,
  TEXT_MAX,
  type AvailabilityResponse,
  type CheckInInput,
  type Country,
  type Guest,
  type IdType,
  type MoveRoomInput,
  type NewReservation,
  type RoomOption,
} from "@/lib/schemas";

type Result<T = undefined> = { ok: true; data: T } | { ok: false; error: string };

const idSchema = z.number().int().positive();

function failure(error: unknown, what = "reservation"): { ok: false; error: string } {
  unstable_rethrow(error); // redirect("/login") on an expired session, and Next.js internals
  if (error instanceof OdooError) {
    // 409 room_unavailable / no_availability and 422 carry Odoo's own explanation.
    if (error.status === 409 || error.status === 422) return { ok: false, error: error.message };
    if (error.status === 400) return { ok: false, error: error.message };
    if (error.status === 403) return { ok: false, error: `You are not allowed to change this ${what}.` };
    if (error.status === 404) return { ok: false, error: `This ${what} no longer exists.` };
  }
  console.error(error);
  return { ok: false, error: "The hotel server is not responding. Try again in a moment." };
}

function invalid(error: z.ZodError): { ok: false; error: string } {
  return { ok: false, error: error.issues[0]?.message ?? "Check the form." };
}

// --- booking ----------------------------------------------------------------------------------

const availabilityInput = z
  .object({
    propertyId: idSchema,
    arrival: z.string().refine(isIsoDate, "Choose an arrival date."),
    departure: z.string().refine(isIsoDate, "Choose a departure date."),
    ratePlanId: idSchema.optional(),
  })
  .refine((v) => v.departure > v.arrival, { message: "Departure must be after arrival (at least one night)." });

/** Free rooms and prices per room type for the booking form. */
export async function loadAvailability(input: z.input<typeof availabilityInput>): Promise<Result<AvailabilityResponse>> {
  const parsed = availabilityInput.safeParse(input);
  if (!parsed.success) return invalid(parsed.error);
  const { propertyId, arrival, departure, ratePlanId } = parsed.data;
  try {
    return { ok: true, data: await getAvailability({ propertyId, dateFrom: arrival, dateTo: departure, ratePlanId }) };
  } catch (error) {
    return failure(error);
  }
}

/** Guest search for the booking form: contact data only, never ID data. */
export async function findGuests(q: string): Promise<Result<Guest[]>> {
  const text = typeof q === "string" ? q.trim().slice(0, TEXT_MAX) : "";
  if (text.length < 2) return { ok: true, data: [] };
  try {
    const guests = await searchGuests(text);
    return { ok: true, data: guests.map(({ id, name, phone, email }) => ({ id, name, phone, email })) };
  } catch (error) {
    return failure(error, "guest");
  }
}

/** Create (and by default confirm) a reservation, then open it. */
export async function createReservationAction(input: NewReservation): Promise<Result> {
  const parsed = newReservationSchema.safeParse(input);
  if (!parsed.success) return invalid(parsed.error);
  const { rooms, guest, guest_id, external_ref, notes, deposit, ...rest } = parsed.data;
  let id: number;
  try {
    const reservation = await createReservation({
      ...rest,
      ...(guest_id ? { guest_id } : {}),
      ...(guest
        ? { guest: { name: guest.name, ...(guest.phone ? { phone: guest.phone } : {}), ...(guest.email ? { email: guest.email } : {}) } }
        : {}),
      ...(external_ref ? { external_ref } : {}),
      ...(notes ? { notes } : {}),
      lines: rooms.flatMap(({ room_type_id, quantity }) => Array.from({ length: quantity }, () => ({ room_type_id }))),
    });
    id = reservation.id;
  } catch (error) {
    return failure(error);
  }
  if (deposit) {
    // The booking is saved either way; a failed deposit is reported on the reservation page.
    try {
      const { room_folio_id } = await getReservationFolios(id);
      if (!room_folio_id) throw new Error("no folio");
      await takePayment(room_folio_id, { method: deposit.method, amount: deposit.amount, ...(deposit.reference ? { reference: deposit.reference } : {}) });
    } catch (error) {
      unstable_rethrow(error);
      console.error(error);
      redirect(`/reservations/${id}?deposit=failed`);
    }
  }
  redirect(`/reservations/${id}`);
}

// --- status changes ---------------------------------------------------------------------------

const SIMPLE_ACTIONS = {
  confirm: "confirm",
  cancel: "cancel",
  no_show: "no-show",
  reset_to_draft: "reset-to-draft",
} as const satisfies Record<string, ReservationActionPath>;

export type SimpleAction = keyof typeof SIMPLE_ACTIONS;

/** Confirm, cancel (optional reason), no-show or reset to draft. */
export async function changeReservationState(id: number, action: SimpleAction, reason?: string): Promise<Result> {
  if (!idSchema.safeParse(id).success || !(action in SIMPLE_ACTIONS)) return { ok: false, error: "Unknown action." };
  const body = action === "cancel" && typeof reason === "string" && reason.trim() ? { reason: reason.trim().slice(0, TEXT_MAX) } : {};
  try {
    await reservationAction(id, SIMPLE_ACTIONS[action], body);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return { ok: true, data: undefined };
}

// --- check-in / check-out ---------------------------------------------------------------------

export type CheckInLine = {
  id: number;
  roomType: string;
  dateFrom: string;
  dateTo: string;
  room: { id: number; number: string } | null;
  /** A room is needed now: the line covers the business date. */
  required: boolean;
  options: RoomOption[];
};

export type CheckInData = {
  reservation: { id: number; name: string; guest: string; arrival: string; departure: string; adults: number; children: number };
  lines: CheckInLine[];
  /** The only place ID data reaches the browser: the check-in dialog of Front Desk and above. */
  registration: { nationalityId: number | null; idType: IdType | null; idNumber: string | null; missing: string[] };
  countries: Country[];
  defaultCountryId: number | null;
};

/** Everything the check-in dialog needs, loaded when it opens. */
export async function loadCheckIn(id: number): Promise<Result<CheckInData>> {
  if (!idSchema.safeParse(id).success) return { ok: false, error: "Unknown reservation." };
  try {
    const [reservation, { countries, defaultId }] = await Promise.all([getReservation(id), getCountries()]);
    const today = reservation.business_date;
    const lines = await Promise.all(
      reservation.lines.map(async (line) => ({
        id: line.id,
        roomType: line.room_type.name,
        dateFrom: line.date_from,
        dateTo: line.date_to,
        room: line.room,
        required: line.date_from <= today && today < line.date_to,
        options: await getRoomOptions(reservation.id, line.id),
      })),
    );
    const { guest } = reservation;
    return {
      ok: true,
      data: {
        reservation: {
          id: reservation.id,
          name: reservation.name,
          guest: guest.name,
          arrival: reservation.arrival_date,
          departure: reservation.departure_date,
          adults: reservation.adults,
          children: reservation.children,
        },
        lines,
        registration: {
          nationalityId: guest.nationality?.id ?? null,
          idType: guest.id_type,
          idNumber: guest.id_number,
          missing: guest.registration_missing,
        },
        countries,
        defaultCountryId: defaultId,
      },
    };
  } catch (error) {
    return failure(error);
  }
}

export async function checkInAction(id: number, input: CheckInInput): Promise<Result> {
  const parsed = checkInSchema.safeParse(input);
  if (!idSchema.safeParse(id).success) return { ok: false, error: "Unknown reservation." };
  if (!parsed.success) return invalid(parsed.error);
  try {
    await reservationAction(id, "check-in", parsed.data);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return { ok: true, data: undefined };
}

export async function checkOutAction(id: number): Promise<Result> {
  if (!idSchema.safeParse(id).success) return { ok: false, error: "Unknown reservation." };
  try {
    await reservationAction(id, "check-out");
  } catch (error) {
    return failure(error);
  }
  refresh();
  return { ok: true, data: undefined };
}

// --- change dates -----------------------------------------------------------------------------

/** What a change of dates will do to the nights and prices (Odoo decides; this previews). */
export async function previewStayDatesAction(id: number, arrival: string, departure: string): Promise<Result<StayDatesPreview>> {
  const dates = stayDatesSchema.safeParse({ arrival_date: arrival, departure_date: departure });
  if (!idSchema.safeParse(id).success) return { ok: false, error: "Unknown reservation." };
  if (!dates.success) return invalid(dates.error);
  try {
    const reservation = await getReservation(id);
    const availability = await getAvailability({
      propertyId: reservation.property.id,
      dateFrom: arrival,
      dateTo: departure,
      ratePlanId: reservation.rate_plan.id,
    });
    return { ok: true, data: previewStayDates(reservation, arrival, departure, availability.room_types) };
  } catch (error) {
    return failure(error);
  }
}

export async function changeStayDatesAction(id: number, arrival: string, departure: string): Promise<Result> {
  const dates = stayDatesSchema.safeParse({ arrival_date: arrival, departure_date: departure });
  if (!idSchema.safeParse(id).success) return { ok: false, error: "Unknown reservation." };
  if (!dates.success) return invalid(dates.error);
  try {
    await changeStayDates(id, dates.data);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return { ok: true, data: undefined };
}

// --- move room --------------------------------------------------------------------------------

/** Rooms of the line's type, free from the night of `date` on. */
export async function loadMoveOptions(id: number, lineId: number, date: string): Promise<Result<RoomOption[]>> {
  if (!idSchema.safeParse(id).success || !idSchema.safeParse(lineId).success || !isIsoDate(date)) {
    return { ok: false, error: "Unknown room line." };
  }
  try {
    return { ok: true, data: await getRoomOptions(id, lineId, date) };
  } catch (error) {
    return failure(error);
  }
}

export async function moveRoomAction(id: number, move: MoveRoomInput): Promise<Result> {
  const parsed = moveRoomSchema.safeParse(move);
  if (!idSchema.safeParse(id).success) return { ok: false, error: "Unknown reservation." };
  if (!parsed.success) return invalid(parsed.error);
  try {
    await moveRoom(id, parsed.data);
  } catch (error) {
    return failure(error);
  }
  refresh();
  return { ok: true, data: undefined };
}
