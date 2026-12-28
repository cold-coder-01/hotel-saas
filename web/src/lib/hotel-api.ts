import "server-only";

import { redirect } from "next/navigation";
import { z } from "zod";

import { requireSession } from "@/lib/auth";
import { OdooError, odooFetch } from "@/lib/odoo";
import {
  availabilityResponseSchema,
  countriesResponseSchema,
  guestsResponseSchema,
  propertiesResponseSchema,
  ratePlansResponseSchema,
  reservationResponseSchema,
  reservationsResponseSchema,
  roomBlockResponseSchema,
  roomBlocksResponseSchema,
  roomOptionsResponseSchema,
  tapeChartResponseSchema,
  roomResponseSchema,
  roomsResponseSchema,
  roomTypesResponseSchema,
  type AvailabilityResponse,
  type Country,
  type GuestWithRegistration,
  type Property,
  type RatePlan,
  type Reservation,
  type ReservationState,
  type ReservationSummary,
  type RoomBlock,
  type RoomBlockInput,
  type RoomOption,
  type MoveRoomInput,
  type StayDates,
  type TapeChart,
  type Room,
  type RoomCounts,
  type RoomPatch,
  type RoomStatus,
  type RoomTypesResponse,
} from "@/lib/schemas";
import {
  billToPartnersResponseSchema,
  dashboardSchema,
  folioResponseSchema,
  foliosResponseSchema,
  paymentMethodsResponseSchema,
  reservationFoliosSchema,
  routeResponseSchema,
  servicesResponseSchema,
  splitResponseSchema,
  transferResponseSchema,
  type BillToPartner,
  type ChargeInput,
  type Dashboard,
  type Folio,
  type FolioSummary,
  type PaymentInput,
  type PaymentMethodOption,
  type ReservationFolios,
  type Service,
  type SplitInput,
} from "@/lib/folio-schemas";

type Method = "GET" | "POST" | "PATCH";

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

// --- reservations (Front Desk and above; hotel_api answers 403 to Housekeeping) -------------------

export async function getAvailability(params: {
  propertyId: number;
  dateFrom: string;
  dateTo: string;
  ratePlanId?: number;
}): Promise<AvailabilityResponse> {
  const path = `/availability${query({
    property_id: params.propertyId,
    date_from: params.dateFrom,
    date_to: params.dateTo,
    rate_plan_id: params.ratePlanId,
  })}`;
  return call(availabilityResponseSchema, path);
}

export async function getTapeChart(propertyId: number, dateFrom: string, dateTo: string): Promise<TapeChart> {
  return call(tapeChartResponseSchema, `/tape-chart${query({ property_id: propertyId, date_from: dateFrom, date_to: dateTo })}`);
}

export type ReservationView = "arrivals" | "in_house" | "departures";

export async function getReservations(params: {
  propertyId?: number;
  states?: ReservationState[];
  view?: ReservationView;
  q?: string;
  limit?: number;
  offset?: number;
}): Promise<{ reservations: ReservationSummary[]; total: number; business_date: string | null }> {
  const path = `/reservations${query({
    property_id: params.propertyId,
    state: params.states?.length ? params.states.join(",") : undefined,
    view: params.view,
    q: params.q || undefined,
    limit: params.limit,
    offset: params.offset,
  })}`;
  return call(reservationsResponseSchema, path);
}

export async function getReservation(id: number): Promise<Reservation> {
  return (await call(reservationResponseSchema, `/reservations/${id}`)).reservation;
}

/** Body as hotel_api's POST /reservations expects it (see controllers/reservations.py). */
export type CreateReservationBody = {
  property_id: number;
  arrival_date: string;
  departure_date: string;
  adults: number;
  children: number;
  rate_plan_id: number;
  source: string;
  guest_id?: number;
  guest?: { name: string; phone?: string; email?: string };
  lines: { room_type_id: number }[];
  external_ref?: string;
  notes?: string;
  confirm: boolean;
};

export async function createReservation(body: CreateReservationBody): Promise<Reservation> {
  return (await call(reservationResponseSchema, "/reservations", { method: "POST", body })).reservation;
}

export type ReservationActionPath = "confirm" | "cancel" | "no-show" | "reset-to-draft" | "check-in" | "check-out";

export async function reservationAction(id: number, action: ReservationActionPath, body: object = {}): Promise<Reservation> {
  return (await call(reservationResponseSchema, `/reservations/${id}/${action}`, { method: "POST", body })).reservation;
}

/** Rooms of the line's type; `free` from the night of `date` on (default: the whole line). */
export async function getRoomOptions(reservationId: number, lineId: number, date?: string): Promise<RoomOption[]> {
  const path = `/reservations/${reservationId}/room-options${query({ line_id: lineId, date })}`;
  return (await call(roomOptionsResponseSchema, path)).rooms;
}

export async function searchGuests(q: string): Promise<GuestWithRegistration[]> {
  return (await call(guestsResponseSchema, `/guests${query({ q })}`)).guests;
}

export async function getCountries(): Promise<{ countries: Country[]; defaultId: number | null }> {
  const data = await call(countriesResponseSchema, "/countries");
  return { countries: data.countries, defaultId: data.default_id };
}

export async function getRatePlans(propertyId: number, date?: string): Promise<RatePlan[]> {
  return (await call(ratePlansResponseSchema, `/rate-plans${query({ property_id: propertyId, date })}`)).rate_plans;
}

/** New stay dates: kept nights keep their confirmed price, added nights get today's rate (hotel_reservation). */
export async function changeStayDates(id: number, dates: StayDates): Promise<Reservation> {
  return (await call(reservationResponseSchema, `/reservations/${id}`, { method: "PATCH", body: dates })).reservation;
}

export async function moveRoom(id: number, move: MoveRoomInput): Promise<Reservation> {
  return (await call(reservationResponseSchema, `/reservations/${id}/move-room`, { method: "POST", body: move })).reservation;
}

// --- out-of-order blocks -----------------------------------------------------------------------

/** Blocks of a property that end after `from` (current and future ones when `from` is today). */
export async function getRoomBlocks(propertyId: number, from?: string): Promise<RoomBlock[]> {
  return (await call(roomBlocksResponseSchema, `/room-blocks${query({ property_id: propertyId, date_from: from })}`)).blocks;
}

export async function createRoomBlock(input: RoomBlockInput): Promise<RoomBlock> {
  const block = (await call(roomBlockResponseSchema, "/room-blocks", { method: "POST", body: input })).block;
  if (!block) throw new OdooError(502, "bad_response", "Unexpected response from the hotel server");
  return block;
}

/** Ending a block on (or before) its first day removes it: then null. */
export async function updateRoomBlock(
  id: number,
  patch: Partial<Pick<RoomBlockInput, "date_from" | "date_to" | "reason">>,
): Promise<RoomBlock | null> {
  return (await call(roomBlockResponseSchema, `/room-blocks/${id}`, { method: "PATCH", body: patch })).block;
}

// --- folios (Front Desk and above; Manager for voids, refunds, master folios, the dashboard) --------

export async function getReservationFolios(reservationId: number): Promise<ReservationFolios> {
  return call(reservationFoliosSchema, `/reservations/${reservationId}/folios`);
}

export async function getFolio(id: number): Promise<Folio> {
  return (await call(folioResponseSchema, `/folios/${id}`)).folio;
}

export async function getMasterFolios(propertyId?: number, states?: ("open" | "invoiced")[]): Promise<FolioSummary[]> {
  const path = `/folios${query({ property_id: propertyId, state: states?.length ? states.join(",") : undefined })}`;
  return (await call(foliosResponseSchema, path)).folios;
}

/** A folio for a stay (e.g. bill to company; `route_room_charges` sends the room nights to it) or a master folio. */
export async function createFolio(body: {
  partner_id: number;
  reservation_id?: number;
  property_id?: number;
  note?: string;
  route_room_charges?: boolean;
}): Promise<Folio> {
  return (await call(folioResponseSchema, "/folios", { method: "POST", body })).folio;
}

export async function routeRoomCharges(reservationId: number, folioId: number): Promise<void> {
  await call(routeResponseSchema, `/reservations/${reservationId}/room-folio`, { method: "POST", body: { folio_id: folioId } });
}

export async function addCharge(folioId: number, charge: ChargeInput): Promise<Folio> {
  return (await call(folioResponseSchema, `/folios/${folioId}/charges`, { method: "POST", body: charge })).folio;
}

export async function takePayment(folioId: number, payment: PaymentInput): Promise<Folio> {
  return (await call(folioResponseSchema, `/folios/${folioId}/payments`, { method: "POST", body: payment })).folio;
}

export async function refundPayment(folioId: number, payment: PaymentInput): Promise<Folio> {
  return (await call(folioResponseSchema, `/folios/${folioId}/refunds`, { method: "POST", body: payment })).folio;
}

export async function transferLines(folioId: number, lineIds: number[], targetFolioId: number): Promise<void> {
  await call(transferResponseSchema, `/folios/${folioId}/transfer`, {
    method: "POST",
    body: { line_ids: lineIds, target_folio_id: targetFolioId },
  });
}

export async function splitLine(lineId: number, split: SplitInput): Promise<void> {
  await call(splitResponseSchema, `/folio-lines/${lineId}/split`, { method: "POST", body: split });
}

export async function voidLine(lineId: number, reason: string): Promise<void> {
  await call(folioResponseSchema, `/folio-lines/${lineId}/void`, { method: "POST", body: { reason } });
}

export async function invoiceFolio(folioId: number): Promise<Folio> {
  return (await call(folioResponseSchema, `/folios/${folioId}/invoice`, { method: "POST", body: {} })).folio;
}

export async function getPaymentMethods(): Promise<PaymentMethodOption[]> {
  return (await call(paymentMethodsResponseSchema, "/payment-methods")).payment_methods;
}

export async function getServices(): Promise<Service[]> {
  return (await call(servicesResponseSchema, "/services")).services;
}

export async function searchBillTo(q: string): Promise<BillToPartner[]> {
  return (await call(billToPartnersResponseSchema, `/bill-to-partners${query({ q: q || undefined })}`)).partners;
}

export async function getDashboard(propertyId: number): Promise<Dashboard> {
  return call(dashboardSchema, `/dashboard${query({ property_id: propertyId })}`);
}
