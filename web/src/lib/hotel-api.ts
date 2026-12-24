import "server-only";

import { redirect } from "next/navigation";
import { z } from "zod";

import { requireSession } from "@/lib/auth";
import { OdooError, odooFetch } from "@/lib/odoo";
import {
  propertiesResponseSchema,
  roomResponseSchema,
  roomsResponseSchema,
  roomTypesResponseSchema,
  type Property,
  type Room,
  type RoomCounts,
  type RoomPatch,
  type RoomStatus,
  type RoomTypesResponse,
} from "@/lib/schemas";

type Method = "GET" | "PATCH";

/** Calls hotel_api as the signed-in user and validates the response against `schema`. */
async function call<S extends z.ZodType>(
  schema: S,
  path: string,
  options: { method?: Method; body?: unknown } = {},
): Promise<z.infer<S>> {
  const { tenant, session } = await requireSession();
  let data: unknown;
  try {
    data = await odooFetch<unknown>(tenant, path, { ...options, token: session.token });
  } catch (error) {
    // Expired or revoked API key: sign in again.
    if (error instanceof OdooError && error.status === 401) redirect("/login");
    throw error;
  }
  const parsed = schema.safeParse(data);
  if (!parsed.success) {
    console.error(`Unexpected response from ${path}:\n${z.prettifyError(parsed.error)}`);
    throw new OdooError(502, "bad_response", "Unexpected response from the hotel server");
  }
  return parsed.data;
}

function query(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export async function getProperties(): Promise<Property[]> {
  return (await call(propertiesResponseSchema, "/properties")).properties;
}

export type RoomQuery = { propertyId?: number; floorId?: number; roomTypeId?: number; status?: RoomStatus };

/** Rooms plus per-status counts. Counts follow property/floor/type but ignore `status`. */
export async function getRooms(filters: RoomQuery = {}): Promise<{ rooms: Room[]; counts: RoomCounts }> {
  const { status } = filters;
  const path = `/rooms${query({
    property_id: filters.propertyId,
    floor_id: filters.floorId,
    room_type_id: filters.roomTypeId,
    // "dirty" means dirty *and in order*: out-of-order rooms have their own status.
    housekeeping_state: status && status !== "out_of_order" ? status : undefined,
    out_of_order: status === undefined ? undefined : status === "out_of_order",
  })}`;
  return call(roomsResponseSchema, path);
}

export async function getRoomTypes(params: {
  propertyId?: number;
  ratePlanId?: number;
  date?: string; // YYYY-MM-DD; Odoo defaults to today in the property's timezone
}): Promise<RoomTypesResponse> {
  const path = `/room-types${query({ property_id: params.propertyId, rate_plan_id: params.ratePlanId, date: params.date })}`;
  return call(roomTypesResponseSchema, path);
}

export async function updateRoom(roomId: number, patch: RoomPatch): Promise<Room> {
  return (await call(roomResponseSchema, `/rooms/${roomId}`, { method: "PATCH", body: patch })).room;
}
