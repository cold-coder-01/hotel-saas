import { Suspense } from "react";

import { ListSkeleton, NoProperty } from "@/components/reservations/empty-state";
import { requireManager } from "@/lib/auth";
import { currentProperty } from "@/lib/current-property";
import { formatDayLong } from "@/lib/dates";
import { getRoomBlocks, getRooms } from "@/lib/hotel-api";

import { BlocksManager } from "./blocks-manager";

export const metadata = { title: "Out of order" };

export default function RoomBlocksPage({ searchParams }: PageProps<"/room-blocks">) {
  return (
    <div className="mx-auto max-w-5xl space-y-4 px-4 py-5 sm:px-6 sm:py-8">
      <Suspense fallback={<ListSkeleton rows={4} />}>
        <RoomBlocks searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function RoomBlocks({ searchParams }: { searchParams: PageProps<"/room-blocks">["searchParams"] }) {
  await requireManager();
  const params = await searchParams;
  const { property } = await currentProperty(params.property);
  if (!property) return <NoProperty />;
  const today = property.business_date;
  const [blocks, { rooms }] = await Promise.all([getRoomBlocks(property.id, today), getRooms({ propertyId: property.id })]);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Out of order</h1>
        <p className="text-sm text-slate-500">
          {property.name} · current and planned periods from {formatDayLong(today)}. A room out of order can&apos;t be
          sold or given to a guest; it can&apos;t be blocked over nights already booked.
        </p>
      </div>
      <BlocksManager
        today={today}
        blocks={blocks}
        rooms={rooms.map((room) => ({ id: room.id, label: `${room.number} · ${room.room_type.code}` }))}
      />
    </div>
  );
}
