import Link from "next/link";

import { ROOM_STATUSES, type RoomCounts } from "@/lib/schemas";

import { roomsHref, type RoomFilters } from "./filters";
import { STATUS_META } from "./status";

/** "All" plus one chip per status with its count; tapping one filters the map. */
export function StatusChips({ counts, filters }: { counts: RoomCounts; filters: RoomFilters }) {
  const base = "flex min-h-10 shrink-0 items-center gap-2 rounded-full border px-3.5 text-sm font-medium transition";
  const idle = "border-slate-200 bg-white text-slate-700 hover:border-slate-300";

  return (
    <nav aria-label="Filter by status" className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:px-0">
      <Link
        href={roomsHref({ ...filters, status: undefined })}
        scroll={false}
        aria-current={!filters.status ? "true" : undefined}
        className={`${base} ${!filters.status ? "border-slate-900 bg-slate-900 text-white" : idle}`}
      >
        All <span className="tabular-nums opacity-80">{counts.total}</span>
      </Link>
      {ROOM_STATUSES.map((status) => {
        const meta = STATUS_META[status];
        const active = filters.status === status;
        return (
          <Link
            key={status}
            href={roomsHref({ ...filters, status: active ? undefined : status })}
            scroll={false}
            aria-current={active ? "true" : undefined}
            className={`${base} ${active ? meta.chip : idle}`}
          >
            <span className={`h-2.5 w-2.5 rounded-full ${active ? "bg-white" : meta.dot}`} aria-hidden="true" />
            {meta.label} <span className="tabular-nums opacity-80">{counts[status]}</span>
          </Link>
        );
      })}
    </nav>
  );
}
