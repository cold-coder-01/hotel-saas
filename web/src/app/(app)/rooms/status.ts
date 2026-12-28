// Colour, label and icon per room status. State is never shown by colour alone.
import { CleanIcon, DirtyIcon, InspectedIcon, OutOfOrderIcon } from "@/components/icons";
import type { HousekeepingState, Room, RoomOccupancy, RoomPatch, RoomStatus } from "@/lib/schemas";

type StatusMeta = {
  label: string;
  hint: string;
  tile: string; // room tile
  chip: string; // filter chip when selected
  dot: string;
  Icon: typeof CleanIcon;
};

export const STATUS_META: Record<RoomStatus, StatusMeta> = {
  inspected: {
    label: "Inspected",
    hint: "Ready to sell",
    tile: "border-emerald-300 bg-emerald-50 text-emerald-900",
    chip: "border-emerald-600 bg-emerald-600 text-white",
    dot: "bg-emerald-500",
    Icon: InspectedIcon,
  },
  clean: {
    label: "Clean",
    hint: "Waiting for inspection",
    tile: "border-sky-300 bg-sky-50 text-sky-900",
    chip: "border-sky-600 bg-sky-600 text-white",
    dot: "bg-sky-500",
    Icon: CleanIcon,
  },
  dirty: {
    label: "Dirty",
    hint: "Needs cleaning",
    tile: "border-amber-300 bg-amber-50 text-amber-900",
    chip: "border-amber-500 bg-amber-500 text-white",
    dot: "bg-amber-500",
    Icon: DirtyIcon,
  },
  out_of_order: {
    label: "Out of order",
    hint: "Not sellable",
    tile: "border-slate-800 text-white bg-[repeating-linear-gradient(135deg,var(--color-slate-800)_0_8px,var(--color-slate-700)_8px_16px)]",
    chip: "border-slate-800 bg-slate-800 text-white",
    dot: "bg-slate-700",
    Icon: OutOfOrderIcon,
  },
};

// Housekeeping buttons in workflow order.
export const HOUSEKEEPING_ORDER: HousekeepingState[] = ["dirty", "clean", "inspected"];

/** The room as it will look once `patch` is saved (for optimistic updates). */
export function applyPatch(room: Room, patch: RoomPatch): Room {
  const next: Room = { ...room };
  if (patch.housekeeping_state !== undefined) next.housekeeping_state = patch.housekeeping_state;
  if (patch.is_out_of_order !== undefined) next.is_out_of_order = patch.is_out_of_order;
  if (patch.out_of_order_reason !== undefined) next.out_of_order_reason = patch.out_of_order_reason;
  if (!next.is_out_of_order) next.out_of_order_reason = null;
  next.status = next.is_out_of_order ? "out_of_order" : next.housekeeping_state;
  return next;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/**
 * "14:05 on 23 Dec" from an ISO timestamp that Odoo already gave in the property's timezone.
 * Plain string handling: no Date, so it renders the same on server and client in any timezone.
 */
export function formatChangedAt(iso: string | null): string | null {
  const match = iso ? /^\d{4}-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso) : null;
  if (!match) return null;
  const [, month, day, hour, minute] = match;
  return `${hour}:${minute} on ${Number(day)} ${MONTHS[Number(month) - 1]}`;
}

/** Occupancy from reservations, shown to every role (no guest data). */
export const OCCUPANCY_META: Record<RoomOccupancy, { label: string; badge: string }> = {
  vacant: { label: "Vacant", badge: "" },
  arriving: { label: "Arriving", badge: "bg-sky-600 text-white" },
  occupied: { label: "Occupied", badge: "bg-teal-700 text-white" },
  departing: { label: "Due out", badge: "bg-amber-600 text-white" },
};
