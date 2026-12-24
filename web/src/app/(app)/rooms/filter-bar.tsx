"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { roomsHref, type RoomFilters } from "./filters";

type Option = { id: number; name: string };

type Props = {
  properties: Option[];
  floors: Option[];
  types: Option[];
  filters: RoomFilters; // property is always set (the shown property)
};

const selectClass =
  "h-11 min-w-0 shrink-0 rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 outline-none transition focus:border-teal-600 focus:ring-4 focus:ring-teal-600/15";

export function FilterBar({ properties, floors, types, filters }: Props) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();

  function update(next: RoomFilters) {
    startTransition(() => router.replace(roomsHref(next), { scroll: false }));
  }

  const toNumber = (value: string) => (value ? Number(value) : undefined);
  const narrowed = Boolean(filters.floor || filters.type || filters.status);

  return (
    <div className="-mx-4 flex items-center gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:px-0">
      {properties.length > 1 ? (
        <label className="contents">
          <span className="sr-only">Property</span>
          <select
            className={selectClass}
            value={filters.property ?? ""}
            // A new property has other floors and room types: reset those filters.
            onChange={(e) => update({ property: toNumber(e.target.value), status: filters.status })}
          >
            {properties.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
      ) : null}

      {floors.length > 0 ? (
        <label className="contents">
          <span className="sr-only">Floor</span>
          <select
            className={selectClass}
            value={filters.floor ?? ""}
            onChange={(e) => update({ ...filters, floor: toNumber(e.target.value) })}
          >
            <option value="">All floors</option>
            {floors.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        </label>
      ) : null}

      <label className="contents">
        <span className="sr-only">Room type</span>
        <select
          className={selectClass}
          value={filters.type ?? ""}
          onChange={(e) => update({ ...filters, type: toNumber(e.target.value) })}
        >
          <option value="">All room types</option>
          {types.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </select>
      </label>

      {narrowed ? (
        <Link
          href={roomsHref({ property: filters.property })}
          scroll={false}
          className="flex h-11 shrink-0 items-center px-2 text-sm font-medium text-teal-700 hover:underline"
        >
          Clear filters
        </Link>
      ) : null}

      <span role="status" aria-live="polite" className="shrink-0 text-xs text-slate-500">
        {pending ? "Loading…" : ""}
      </span>
    </div>
  );
}
