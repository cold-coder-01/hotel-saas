// Zod schemas for hotel_api responses (keep in step with odoo/addons/hotel_api/controllers/serializers.py).
// No server-only imports: client components import the types from here.
import { z } from "zod";

export const HOUSEKEEPING_STATES = ["dirty", "clean", "inspected"] as const;
export const ROOM_STATUSES = ["inspected", "clean", "dirty", "out_of_order"] as const;
export const OUT_OF_ORDER_REASON_MAX = 200;

export const housekeepingStateSchema = z.enum(HOUSEKEEPING_STATES);
export const roomStatusSchema = z.enum(ROOM_STATUSES);

const id = z.number().int().positive();
const count = z.number().int().nonnegative();
const ref = z.object({ id, name: z.string() });

export const propertySchema = z.object({
  id,
  name: z.string(),
  code: z.string(),
  company: ref,
  currency: z.string(),
  tz: z.string(),
  room_count: count,
});

export const roomSchema = z.object({
  id,
  number: z.string(),
  status: roomStatusSchema,
  housekeeping_state: housekeepingStateSchema,
  is_out_of_order: z.boolean(),
  out_of_order_reason: z.string().nullable(),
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

export type HousekeepingState = z.infer<typeof housekeepingStateSchema>;
export type RoomStatus = z.infer<typeof roomStatusSchema>;
export type Property = z.infer<typeof propertySchema>;
export type Room = z.infer<typeof roomSchema>;
export type RoomCounts = z.infer<typeof roomCountsSchema>;
export type RoomTypeWithRate = z.infer<typeof roomTypeWithRateSchema>;
export type RoomTypesResponse = z.infer<typeof roomTypesResponseSchema>;
export type RoomPatch = z.infer<typeof roomPatchSchema>;
