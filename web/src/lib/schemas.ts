// Zod schemas for hotel_api responses (keep in step with odoo/addons/hotel_api/controllers/serializers.py).
// No server-only imports: client components import the types from here.
import { z } from "zod";

import { paymentInputSchema } from "@/lib/folio-schemas";

export const HOUSEKEEPING_STATES = ["dirty", "clean", "inspected"] as const;
export const ROOM_STATUSES = ["inspected", "clean", "dirty", "out_of_order"] as const;
export const OUT_OF_ORDER_REASON_MAX = 200;

export const housekeepingStateSchema = z.enum(HOUSEKEEPING_STATES);
export const roomStatusSchema = z.enum(ROOM_STATUSES);

const id = z.number().int().positive();
const count = z.number().int().nonnegative();
const ref = z.object({ id, name: z.string() });

const isoDate = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);

export const propertySchema = z.object({
  id,
  name: z.string(),
  code: z.string(),
  company: ref,
  currency: z.string(),
  tz: z.string(),
  room_count: count,
  business_date: isoDate, // the property's "today"; never the browser clock
});

export const ROOM_OCCUPANCIES = ["vacant", "arriving", "occupied", "departing"] as const;
export const roomOccupancySchema = z.enum(ROOM_OCCUPANCIES);

export const roomSchema = z.object({
  id,
  number: z.string(),
  status: roomStatusSchema,
  housekeeping_state: housekeepingStateSchema,
  is_out_of_order: z.boolean(),
  out_of_order_reason: z.string().nullable(),
  out_of_order_until: isoDate.nullable(),
  occupancy: roomOccupancySchema, // no guest data: Housekeeping sees this too
  property: ref,
  floor: z.object({ id, name: z.string(), level: z.number().int() }).nullable(),
  room_type: z.object({ id, code: z.string(), name: z.string() }),
  max_adults: count,
  max_children: count,
  last_changed_by: z.string().nullable(),
  last_changed_at: z.string().nullable(), // ISO 8601 in the property's timezone
});

export const roomCountsSchema = z.object({
  total: count,
  inspected: count,
  clean: count,
  dirty: count,
  out_of_order: count,
});

export const ratePlanSchema = z.object({
  id,
  code: z.string(),
  name: z.string(),
  vat_included: z.boolean(),
  currency: z.string(),
});

export const roomTypeWithRateSchema = z.object({
  id,
  code: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  max_adults: count,
  max_children: count,
  base_rate: z.number(),
  room_count: count,
  amenities: z.array(z.object({ id, name: z.string(), icon: z.string().nullable() })),
  rate: z.number().nullable(),
});

export const propertiesResponseSchema = z.object({ properties: z.array(propertySchema) });
export const roomsResponseSchema = z.object({ rooms: z.array(roomSchema), counts: roomCountsSchema });
export const roomResponseSchema = z.object({ room: roomSchema });
export const roomTypesResponseSchema = z.object({
  date: z.string(),
  is_weekend: z.boolean(),
  rate_plan: ratePlanSchema.nullable(),
  room_types: z.array(roomTypeWithRateSchema),
});

/** What staff may change on a room (the API rejects anything else). */
export const roomPatchSchema = z
  .object({
    housekeeping_state: housekeepingStateSchema.optional(),
    is_out_of_order: z.boolean().optional(),
    out_of_order_reason: z.string().trim().max(OUT_OF_ORDER_REASON_MAX).nullable().optional(),
  })
  .strict()
  .refine((patch) => Object.keys(patch).length > 0, { message: "Nothing to update." })
  .refine((patch) => !patch.is_out_of_order || Boolean(patch.out_of_order_reason), {
    message: "Give a reason for taking the room out of order.",
    path: ["out_of_order_reason"],
  });

// --- reservations (Front Desk and above) ----------------------------------------------------------

export const RESERVATION_STATES = ["draft", "confirmed", "checked_in", "checked_out", "cancelled", "no_show"] as const;
export const RESERVATION_SOURCES = ["walk_in", "phone", "corporate", "website", "ota"] as const;
export const ID_TYPES = ["fayda", "kebele", "passport", "driving_licence"] as const;
export const RESERVATION_ACTIONS = [
  "confirm", "cancel", "no_show", "check_in", "check_out", "move_room", "reset_to_draft", "take_payment",
] as const;
export const TEXT_MAX = 200;
export const NOTES_MAX = 2000;

export const STATE_LABELS: Record<ReservationState, string> = {
  draft: "Draft",
  confirmed: "Confirmed",
  checked_in: "Checked in",
  checked_out: "Checked out",
  cancelled: "Cancelled",
  no_show: "No-show",
};
export const SOURCE_LABELS: Record<ReservationSource, string> = {
  walk_in: "Walk-in",
  phone: "Phone",
  corporate: "Corporate",
  website: "Website",
  ota: "OTA",
};
export const ID_TYPE_LABELS: Record<IdType, string> = {
  fayda: "Fayda national ID",
  kebele: "Kebele ID",
  passport: "Passport",
  driving_licence: "Driver's licence",
};

const reservationStateSchema = z.enum(RESERVATION_STATES);
const reservationSourceSchema = z.enum(RESERVATION_SOURCES);
const idTypeSchema = z.enum(ID_TYPES);
const roomTypeRef = z.object({ id, code: z.string(), name: z.string() });

/** Contact data only. ID fields are fetched separately, for the check-in dialog. */
export const guestSchema = z.object({
  id,
  name: z.string(),
  phone: z.string().nullable(),
  email: z.string().nullable(),
});

/** What hotel_api returns for Front Desk: contact data plus registration. Never sent to client components whole. */
export const guestWithRegistrationSchema = guestSchema.extend({
  nationality: z.object({ id, code: z.string(), name: z.string() }).nullable(),
  id_type: idTypeSchema.nullable(),
  id_number: z.string().nullable(),
  registration_missing: z.array(z.string()),
});

export const reservationSummarySchema = z.object({
  id,
  name: z.string(),
  state: reservationStateSchema,
  source: reservationSourceSchema,
  property: ref,
  guest: z.object({ id, name: z.string(), phone: z.string().nullable() }),
  arrival_date: isoDate,
  departure_date: isoDate,
  nights: count,
  adults: count,
  children: count,
  rooms: z.array(z.string()),
  room_types: z.array(z.string()),
  amount_total: z.number().nullable(),
  amount_fixed: z.boolean(),
  currency: z.string(),
});

export const reservationLineSchema = z.object({
  id,
  room_type: roomTypeRef,
  room: z.object({ id, number: z.string() }).nullable(),
  date_from: isoDate,
  date_to: isoDate,
  nights: count,
  amount: z.number(),
});

export const reservationSchema = reservationSummarySchema.extend({
  guest: guestWithRegistrationSchema,
  agency: ref.nullable(),
  external_ref: z.string().nullable(),
  rate_plan: ratePlanSchema,
  notes: z.string().nullable(),
  cancel_reason: z.string().nullable(),
  checked_in_at: z.string().nullable(),
  checked_out_at: z.string().nullable(),
  lines: z.array(reservationLineSchema),
  nights_detail: z.array(z.object({ date: isoDate, line_id: id, price: z.number() })),
  actions: z.array(z.enum(RESERVATION_ACTIONS)),
  business_date: isoDate,
});

export const reservationsResponseSchema = z.object({
  reservations: z.array(reservationSummarySchema),
  total: count,
  business_date: isoDate.nullable(),
});
export const reservationResponseSchema = z.object({ reservation: reservationSchema });

const nightAvailabilitySchema = z.object({
  date: isoDate,
  total: count,
  booked: count,
  blocked: count,
  available: z.number().int(), // never negative in practice; not trusted to be
});

export const availabilityResponseSchema = z.object({
  property_id: id,
  date_from: isoDate,
  date_to: isoDate,
  business_date: isoDate,
  rate_plan: ratePlanSchema.nullable(),
  room_types: z.array(
    roomTypeRef.extend({
      max_adults: count,
      max_children: count,
      available: z.number().int(),
      total_price: z.number().nullable(),
      nights: z.array(nightAvailabilitySchema.extend({ price: z.number().nullable() })),
    }),
  ),
});

const tapeStaySchema = z.object({
  kind: z.literal("stay"),
  line_id: id,
  room_id: id.nullable(),
  room_type_id: id,
  date_from: isoDate,
  date_to: isoDate,
  reservation: z.object({
    id,
    name: z.string(),
    state: reservationStateSchema,
    guest: z.string(),
    adults: count,
    children: count,
  }),
});
const tapeBlockSchema = z.object({
  kind: z.literal("block"),
  block_id: id,
  room_id: id,
  date_from: isoDate,
  date_to: isoDate,
  reason: z.string(),
});

export const tapeChartResponseSchema = z.object({
  property_id: id,
  date_from: isoDate,
  date_to: isoDate,
  business_date: isoDate,
  rooms: z.array(
    z.object({
      id,
      number: z.string(),
      housekeeping_state: housekeepingStateSchema,
      is_out_of_order: z.boolean(),
      floor: ref.nullable(),
      room_type: roomTypeRef,
    }),
  ),
  segments: z.array(z.discriminatedUnion("kind", [tapeStaySchema, tapeBlockSchema])),
  unassigned: z.array(tapeStaySchema),
  availability: z.array(z.object({ room_type: roomTypeRef, nights: z.array(nightAvailabilitySchema) })),
});

export const roomOptionsResponseSchema = z.object({
  line_id: id,
  rooms: z.array(
    z.object({
      id,
      number: z.string(),
      housekeeping_state: housekeepingStateSchema,
      is_out_of_order: z.boolean(),
      free: z.boolean(),
      floor: ref.nullable(),
    }),
  ),
});

export const countriesResponseSchema = z.object({
  countries: z.array(z.object({ id, code: z.string(), name: z.string() })),
  default_id: id.nullable(),
});
export const ratePlansResponseSchema = z.object({ rate_plans: z.array(ratePlanSchema) });
export const guestsResponseSchema = z.object({ guests: z.array(guestWithRegistrationSchema) });

export const roomBlockSchema = z.object({
  id,
  room: z.object({ id, number: z.string() }),
  date_from: isoDate,
  date_to: isoDate, // exclusive: the room is back in service on this date
  reason: z.string(),
});
export const roomBlocksResponseSchema = z.object({ blocks: z.array(roomBlockSchema) });
/** null when the change removed the block (ended on its first day). */
export const roomBlockResponseSchema = z.object({ block: roomBlockSchema.nullable() });

// --- input (validated again by Server Actions; Odoo re-checks everything) -------------------------

const optionalText = z.string().trim().max(TEXT_MAX).optional();

export const newGuestSchema = z.object({
  name: z.string().trim().min(2, "Enter the guest's name.").max(TEXT_MAX),
  phone: optionalText,
  email: z.union([z.literal(""), z.email("Enter a valid email address.")]).optional(),
});

export const newReservationSchema = z
  .object({
    property_id: id,
    arrival_date: isoDate,
    departure_date: isoDate,
    adults: z.number().int().min(1).max(50),
    children: z.number().int().min(0).max(50),
    rate_plan_id: id,
    source: reservationSourceSchema,
    guest_id: id.optional(),
    guest: newGuestSchema.optional(),
    rooms: z
      .array(z.object({ room_type_id: id, quantity: z.number().int().min(1).max(50) }))
      .min(1, "Choose at least one room."),
    external_ref: optionalText,
    notes: z.string().trim().max(NOTES_MAX).optional(),
    confirm: z.boolean(),
    // A deposit taken at booking (confirmed bookings only): a payment on the stay's folio.
    deposit: paymentInputSchema.optional(),
  })
  .refine((v) => v.departure_date > v.arrival_date, {
    message: "Departure must be after arrival (at least one night).",
    path: ["departure_date"],
  })
  .refine((v) => Boolean(v.guest_id) !== Boolean(v.guest), { message: "Choose a guest or enter a new one.", path: ["guest"] })
  .refine((v) => !v.deposit || v.confirm, { message: "A deposit needs a confirmed booking.", path: ["deposit"] });

/** Check-in: a room for each line without one, and the guest's registration. */
export const checkInSchema = z.object({
  rooms: z.array(z.object({ line_id: id, room_id: id })),
  guest: z.object({
    nationality_id: id,
    id_type: idTypeSchema,
    id_number: z.string().trim().min(3, "Enter the ID number.").max(TEXT_MAX),
  }),
});

export const stayDatesSchema = z
  .object({ arrival_date: isoDate, departure_date: isoDate })
  .refine((v) => v.departure_date > v.arrival_date, {
    message: "Departure must be after arrival (at least one night).",
    path: ["departure_date"],
  });

export const moveRoomSchema = z.object({ line_id: id, room_id: id, date: isoDate });

export const roomBlockInputSchema = z
  .object({
    room_id: id,
    date_from: isoDate,
    date_to: isoDate,
    reason: z.string().trim().min(1, "Give a reason.").max(TEXT_MAX),
  })
  .refine((v) => v.date_to > v.date_from, { message: "The block must cover at least one night.", path: ["date_to"] });

export type HousekeepingState = z.infer<typeof housekeepingStateSchema>;
export type RoomBlock = z.infer<typeof roomBlockSchema>;
export type StayDates = z.infer<typeof stayDatesSchema>;
export type MoveRoomInput = z.infer<typeof moveRoomSchema>;
export type RoomBlockInput = z.infer<typeof roomBlockInputSchema>;
export type RoomOccupancy = z.infer<typeof roomOccupancySchema>;
export type ReservationState = z.infer<typeof reservationStateSchema>;
export type ReservationSource = z.infer<typeof reservationSourceSchema>;
export type ReservationAction = (typeof RESERVATION_ACTIONS)[number];
export type IdType = z.infer<typeof idTypeSchema>;
export type Guest = z.infer<typeof guestSchema>;
export type GuestWithRegistration = z.infer<typeof guestWithRegistrationSchema>;
export type ReservationSummary = z.infer<typeof reservationSummarySchema>;
export type Reservation = z.infer<typeof reservationSchema>;
export type ReservationLine = z.infer<typeof reservationLineSchema>;
export type AvailabilityResponse = z.infer<typeof availabilityResponseSchema>;
export type TapeChart = z.infer<typeof tapeChartResponseSchema>;
export type RoomOption = z.infer<typeof roomOptionsResponseSchema>["rooms"][number];
export type Country = z.infer<typeof countriesResponseSchema>["countries"][number];
export type RatePlan = z.infer<typeof ratePlanSchema>;
export type NewReservation = z.infer<typeof newReservationSchema>;
export type CheckInInput = z.infer<typeof checkInSchema>;
export type RoomStatus = z.infer<typeof roomStatusSchema>;
export type Property = z.infer<typeof propertySchema>;
export type Room = z.infer<typeof roomSchema>;
export type RoomCounts = z.infer<typeof roomCountsSchema>;
export type RoomTypeWithRate = z.infer<typeof roomTypeWithRateSchema>;
export type RoomTypesResponse = z.infer<typeof roomTypesResponseSchema>;
export type RoomPatch = z.infer<typeof roomPatchSchema>;
