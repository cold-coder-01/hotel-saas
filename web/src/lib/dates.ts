// Business dates are plain "YYYY-MM-DD" strings from Odoo (the property's business date).
// These helpers never read the clock, so they render the same on server and client.

const DAY_MS = 86_400_000;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function isIsoDate(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  return toIso(toUtc(value)) === value; // rejects 2027-02-30
}

function toUtc(iso: string): number {
  const [year, month, day] = iso.split("-").map(Number);
  return Date.UTC(year, month - 1, day);
}

function toIso(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

export function addDays(iso: string, days: number): string {
  return toIso(toUtc(iso) + days * DAY_MS);
}

/** Nights from `from` to `to` (negative if `to` is earlier). */
export function daysBetween(from: string, to: string): number {
  return Math.round((toUtc(to) - toUtc(from)) / DAY_MS);
}

/** The `count` dates starting at `from`. */
export function dateRange(from: string, count: number): string[] {
  return Array.from({ length: count }, (_, i) => addDays(from, i));
}

export function weekday(iso: string): string {
  return WEEKDAYS[new Date(toUtc(iso)).getUTCDay()];
}

/** "4 Jan" */
export function formatDay(iso: string): string {
  const [, month, day] = iso.split("-").map(Number);
  return `${day} ${MONTHS[month - 1]}`;
}

/** "Mon 4 Jan" */
export function formatDayLong(iso: string): string {
  return `${weekday(iso)} ${formatDay(iso)}`;
}

/** "4 – 6 Jan" or "30 Dec – 2 Jan" */
export function formatStay(arrival: string, departure: string): string {
  const [, m1, d1] = arrival.split("-").map(Number);
  const [, m2, d2] = departure.split("-").map(Number);
  return m1 === m2 ? `${d1} – ${d2} ${MONTHS[m2 - 1]}` : `${formatDay(arrival)} – ${formatDay(departure)}`;
}

/** "14:05, 4 Jan" from an ISO timestamp Odoo gave in the property's timezone (string handling only). */
export function formatTimestamp(iso: string | null): string | null {
  const match = iso ? /^\d{4}-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso) : null;
  if (!match) return null;
  const [, month, day, hour, minute] = match;
  return `${hour}:${minute}, ${Number(day)} ${MONTHS[Number(month) - 1]}`;
}

export function formatMoney(amount: number | null, currency: string): string {
  if (amount === null) return "—";
  return `${amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
}

export function nightsLabel(nights: number): string {
  return `${nights} night${nights === 1 ? "" : "s"}`;
}
