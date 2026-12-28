// Preview of a change of stay dates, following hotel_reservation's rules
// (hotel.reservation._apply_stay_dates and hotel.reservation.line._sync_nights):
//   - a line that started on the old arrival starts on the new one; a line that ended on the old
//     departure ends on the new one; everything is clipped to the new stay; empty lines go away;
//   - on a confirmed or checked-in reservation, nights that stay keep their confirmed price,
//     added nights are priced at the rate plan's current price, removed nights are dropped.
// Odoo applies the change; this only shows what it will do. No server-only imports.
import { dateRange, daysBetween } from "@/lib/dates";
import type { AvailabilityResponse, Reservation } from "@/lib/schemas";

export type PreviewNight = {
  date: string;
  lineId: number;
  roomType: string;
  room: string | null;
  price: number | null; // null: the rate plan has no price for that night
  kind: "kept" | "added";
};

export type StayDatesPreview = {
  arrival: string;
  departure: string;
  nights: PreviewNight[];
  removed: { date: string; roomType: string; price: number }[];
  /** Fixed prices (confirmed / checked in) or a quote (draft). */
  pricesFixed: boolean;
  oldTotal: number | null;
  newTotal: number | null;
  /** Added room-type nights that availability says can't be sold (Odoo will refuse them). */
  shortages: { date: string; roomType: string; needed: number; available: number }[];
};

const HOLDING = new Set(["confirmed", "checked_in", "checked_out"]);

export function previewStayDates(
  reservation: Reservation,
  arrival: string,
  departure: string,
  availability: AvailabilityResponse["room_types"],
): StayDatesPreview {
  const pricesFixed = HOLDING.has(reservation.state);
  const oldArrival = reservation.arrival_date;
  const oldDeparture = reservation.departure_date;
  const kept = new Map(reservation.nights_detail.map((n) => [`${n.line_id}|${n.date}`, n.price]));
  const prices = new Map(availability.map((t) => [t.id, new Map(t.nights.map((n) => [n.date, n.price]))]));
  const left = new Map(availability.map((t) => [t.id, new Map(t.nights.map((n) => [n.date, n.available]))]));

  const nights: PreviewNight[] = [];
  const needed = new Map<string, { date: string; typeId: number; roomType: string; count: number }>();
  for (const line of reservation.lines) {
    const from = line.date_from === oldArrival ? arrival : line.date_from;
    const to = line.date_to === oldDeparture ? departure : line.date_to;
    const start = from < arrival ? arrival : from;
    const end = to > departure ? departure : to;
    if (end <= start) continue;
    for (const date of dateRange(start, daysBetween(start, end))) {
      const confirmed = kept.get(`${line.id}|${date}`);
      const isKept = pricesFixed && confirmed !== undefined;
      const wasHeld = pricesFixed && date >= line.date_from && date < line.date_to;
      nights.push({
        date,
        lineId: line.id,
        roomType: line.room_type.name,
        room: line.room?.number ?? null,
        price: isKept ? confirmed : (prices.get(line.room_type.id)?.get(date) ?? null),
        kind: isKept ? "kept" : "added",
      });
      // Inventory is only needed for nights this line doesn't hold yet.
      if (!wasHeld) {
        const key = `${line.room_type.id}|${date}`;
        const entry = needed.get(key) ?? { date, typeId: line.room_type.id, roomType: line.room_type.name, count: 0 };
        entry.count += 1;
        needed.set(key, entry);
      }
    }
  }
  nights.sort((a, b) => a.date.localeCompare(b.date) || a.lineId - b.lineId);

  const remaining = new Set(nights.filter((n) => n.kind === "kept").map((n) => `${n.lineId}|${n.date}`));
  const types = new Map(reservation.lines.map((l) => [l.id, l.room_type.name]));
  const removed = pricesFixed
    ? reservation.nights_detail
        .filter((n) => !remaining.has(`${n.line_id}|${n.date}`))
        .map((n) => ({ date: n.date, roomType: types.get(n.line_id) ?? "", price: n.price }))
    : [];

  const shortages = [...needed.values()]
    .map((n) => ({ date: n.date, roomType: n.roomType, needed: n.count, available: left.get(n.typeId)?.get(n.date) ?? 0 }))
    .filter((n) => n.available < n.needed);

  const newTotal = nights.every((n) => n.price !== null) ? nights.reduce((sum, n) => sum + (n.price ?? 0), 0) : null;
  return {
    arrival,
    departure,
    nights,
    removed,
    pricesFixed,
    oldTotal: reservation.amount_total,
    newTotal,
    shortages,
  };
}
