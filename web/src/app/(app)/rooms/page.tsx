import { Suspense } from "react";

import { getProperties, getRooms } from "@/lib/hotel-api";
import type { Room } from "@/lib/schemas";

import { AutoRefresh } from "./auto-refresh";
import { FilterBar } from "./filter-bar";
import { parseRoomFilters } from "./filters";
import { RoomMap } from "./room-map";
import { StatusChips } from "./status-chips";

export const metadata = { title: "Rooms" };

export default function RoomsPage({ searchParams }: PageProps<"/rooms">) {
  return (
    <div className="mx-auto max-w-7xl space-y-4 px-4 py-5 sm:px-6 sm:py-8">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Rooms</h1>
        <p className="text-sm text-slate-500">Tap a room to change its housekeeping status.</p>
      </div>
      {/* searchParams, the session and Odoo are request-time: stream them in. */}
      <Suspense fallback={<RoomsSkeleton />}>
        <RoomsView searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

function uniqueById<T extends { id: number }>(items: T[]): T[] {
  return [...new Map(items.map((item) => [item.id, item])).values()];
}

async function RoomsView({ searchParams }: { searchParams: PageProps<"/rooms">["searchParams"] }) {
  const filters = parseRoomFilters(await searchParams);
  const properties = await getProperties();
  if (properties.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
        No property is set up yet. Add one in the Odoo back office under Hotel → Configuration.
      </div>
    );
  }
  const property = properties.find((p) => p.id === filters.property) ?? properties[0];
  const narrowed = Boolean(filters.floor || filters.type || filters.status);

  // All rooms of the property feed the floor/type options; the filtered call feeds the map.
  const [all, shown] = await Promise.all([
    getRooms({ propertyId: property.id }),
    narrowed
      ? getRooms({ propertyId: property.id, floorId: filters.floor, roomTypeId: filters.type, status: filters.status })
      : null,
  ]);
  const view = shown ?? all;
  const floors = uniqueById(all.rooms.map((r) => r.floor).filter((f): f is NonNullable<Room["floor"]> => f !== null));
  const types = uniqueById(all.rooms.map((r) => r.room_type));
  const current = { ...filters, property: property.id };

  return (
    <div className="space-y-5">
      <div className="space-y-3">
        <FilterBar
          properties={properties.map(({ id, name }) => ({ id, name }))}
          floors={floors.map(({ id, name }) => ({ id, name }))}
          types={types.map(({ id, name }) => ({ id, name }))}
          filters={current}
        />
        <StatusChips counts={view.counts} filters={current} />
      </div>
      {view.rooms.length > 0 ? (
        <RoomMap rooms={view.rooms} />
      ) : (
        <p className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
          No rooms match these filters.
        </p>
      )}
      <AutoRefresh />
    </div>
  );
}

function RoomsSkeleton() {
  return (
    <div className="space-y-5" aria-hidden="true">
      <div className="flex gap-2">
        <div className="h-11 w-32 animate-pulse rounded-lg bg-slate-200/70" />
        <div className="h-11 w-40 animate-pulse rounded-lg bg-slate-200/70" />
      </div>
      <div className="grid grid-cols-4 gap-2 sm:grid-cols-6 lg:grid-cols-8 xl:grid-cols-10">
        {Array.from({ length: 20 }, (_, i) => (
          <div key={i} className="min-h-20 animate-pulse rounded-xl bg-slate-200/70" />
        ))}
      </div>
    </div>
  );
}
