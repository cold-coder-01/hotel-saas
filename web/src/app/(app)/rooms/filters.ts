// The /rooms filters live in the URL (shareable, back button works). Shared by server and client.
import { ROOM_STATUSES, type RoomStatus } from "@/lib/schemas";

export type RoomFilters = { property?: number; floor?: number; type?: number; status?: RoomStatus };

type SearchParams = Record<string, string | string[] | undefined>;

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function positiveInt(value: string | string[] | undefined): number | undefined {
  const text = first(value);
  if (!text || !/^\d+$/.test(text)) return undefined;
  const number = Number(text);
  return number > 0 ? number : undefined;
}

/** Invalid values are dropped rather than reported: a bad link just shows all rooms. */
export function parseRoomFilters(params: SearchParams): RoomFilters {
  const status = first(params.status);
  return {
    property: positiveInt(params.property),
    floor: positiveInt(params.floor),
    type: positiveInt(params.type),
    status: (ROOM_STATUSES as readonly string[]).includes(status ?? "") ? (status as RoomStatus) : undefined,
  };
}

export function roomsHref(filters: RoomFilters): string {
  const params = new URLSearchParams();
  if (filters.property) params.set("property", String(filters.property));
  if (filters.floor) params.set("floor", String(filters.floor));
  if (filters.type) params.set("type", String(filters.type));
  if (filters.status) params.set("status", filters.status);
  const text = params.toString();
  return text ? `/rooms?${text}` : "/rooms";
}
