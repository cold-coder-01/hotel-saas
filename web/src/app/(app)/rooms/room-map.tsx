"use client";

import { useOptimistic, useState, useTransition } from "react";

import { updateRoomState } from "@/app/actions/rooms";
import type { Room, RoomPatch } from "@/lib/schemas";

import { RoomPanel } from "./room-panel";
import { OCCUPANCY_META, STATUS_META, applyPatch } from "./status";

type FloorGroup = { key: string; name: string; rooms: Room[] };

/** Rooms arrive sorted by floor level, then room order: keep that order. */
function groupByFloor(rooms: Room[]): FloorGroup[] {
  const groups = new Map<string, FloorGroup>();
  for (const room of rooms) {
    const key = room.floor ? String(room.floor.id) : "none";
    let group = groups.get(key);
    if (!group) {
      group = { key, name: room.floor?.name ?? "No floor", rooms: [] };
      groups.set(key, group);
    }
    group.rooms.push(room);
  }
  return [...groups.values()];
}

export function RoomMap({ rooms }: { rooms: Room[] }) {
  // Tiles change colour at once; the server's answer (via refresh()) replaces the guess.
  const [shownRooms, showChange] = useOptimistic(rooms, (current: Room[], change: { id: number; patch: RoomPatch }) =>
    current.map((room) => (room.id === change.id ? applyPatch(room, change.patch) : room)),
  );
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState<{ roomId: number; message: string } | null>(null);
  const [pending, startTransition] = useTransition();

  const selected = shownRooms.find((room) => room.id === selectedId) ?? null;

  function change(room: Room, patch: RoomPatch) {
    setError(null);
    startTransition(async () => {
      showChange({ id: room.id, patch });
      const result = await updateRoomState(room.id, patch);
      if (!result.ok) setError({ roomId: room.id, message: result.error });
    });
  }

  return (
    <>
      <div className="space-y-6">
        {groupByFloor(shownRooms).map((group) => (
          <section key={group.key} aria-labelledby={`floor-${group.key}`}>
            <h2 id={`floor-${group.key}`} className="mb-2 text-sm font-semibold text-slate-700">
              {group.name} <span className="font-normal text-slate-400">· {group.rooms.length}</span>
            </h2>
            <ul className="grid grid-cols-4 gap-2 sm:grid-cols-6 lg:grid-cols-8 xl:grid-cols-10">
              {group.rooms.map((room) => {
                const meta = STATUS_META[room.status];
                const occupancy = OCCUPANCY_META[room.occupancy];
                return (
                  <li key={room.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(room.id)}
                      aria-label={`Room ${room.number}, ${room.room_type.name}, ${meta.label}, ${occupancy.label}`}
                      className={`flex min-h-20 w-full flex-col items-start justify-between rounded-xl border p-2 text-left transition active:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-600 ${meta.tile}`}
                    >
                      <span className="flex w-full items-center justify-between">
                        <span className="text-base font-semibold tabular-nums">{room.number}</span>
                        <meta.Icon className="h-4 w-4 opacity-80" />
                      </span>
                      <span className="text-[11px] font-medium opacity-80">{room.room_type.code}</span>
                      <span className="flex w-full items-center justify-between gap-1">
                        <span className="truncate text-[11px] leading-tight">{meta.label}</span>
                        {room.occupancy !== "vacant" ? (
                          <span className={`shrink-0 rounded px-1 text-[10px] font-semibold leading-4 ${occupancy.badge}`}>
                            {occupancy.label}
                          </span>
                        ) : null}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>

      {selected ? (
        <RoomPanel
          key={selected.id}
          room={selected}
          pending={pending}
          error={error?.roomId === selected.id ? error.message : null}
          onChange={(patch) => change(selected, patch)}
          onClose={() => {
            setSelectedId(null);
            setError(null);
          }}
        />
      ) : null}
    </>
  );
}
