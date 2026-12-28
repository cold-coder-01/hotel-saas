"use client";

import { useEffect, useState, useTransition } from "react";

import { loadMoveOptions, moveRoomAction } from "@/app/actions/reservations";
import { Dialog, FormError, inputClass, labelClass, primaryButton, secondaryButton } from "@/components/ui/dialog";
import { dateRange, daysBetween, formatDayLong } from "@/lib/dates";
import type { ReservationState, RoomOption } from "@/lib/schemas";

export type MovableLine = {
  id: number;
  roomType: string;
  room: { id: number; number: string } | null;
  dateFrom: string;
  dateTo: string;
};

type Props = { reservationId: number; state: ReservationState; businessDate: string; line: MovableLine };

/** Nights the guest can still be moved from: all of them before check-in, today on once in house. */
export function movableNights(state: ReservationState, businessDate: string, line: MovableLine): string[] {
  const first = state === "checked_in" && businessDate > line.dateFrom ? businessDate : line.dateFrom;
  return first < line.dateTo ? dateRange(first, daysBetween(first, line.dateTo)) : [];
}

/** "Move" button of a room line, with its dialog. */
export function MoveRoomButton(props: Props) {
  const [open, setOpen] = useState(false);
  if (movableNights(props.state, props.businessDate, props.line).length === 0) return null;
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={`${secondaryButton} h-9 px-3`}>
        {props.line.room ? "Move" : "Assign room"}
      </button>
      {open ? <MoveRoomDialog {...props} onClose={() => setOpen(false)} /> : null}
    </>
  );
}

function MoveRoomDialog({ reservationId, state, businessDate, line, onClose }: Props & { onClose: () => void }) {
  const nights = movableNights(state, businessDate, line);
  const [date, setDate] = useState(nights[0]);
  const [options, setOptions] = useState<{ date: string; rooms: RoomOption[] } | { date: string; error: string } | null>(null);
  const [roomId, setRoomId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  // An in-house guest moves into a room today: it must be ready (Odoo checks the same).
  const needsReadyRoom = state === "checked_in" && line.dateFrom <= businessDate && businessDate < line.dateTo;

  useEffect(() => {
    let active = true;
    loadMoveOptions(reservationId, line.id, date).then((result) => {
      if (!active) return;
      setOptions(result.ok ? { date, rooms: result.data } : { date, error: result.error });
    });
    return () => {
      active = false;
    };
  }, [reservationId, line.id, date]);

  const current = options?.date === date ? options : null;
  const rooms = current && "rooms" in current ? current.rooms : [];
  const usable = (room: RoomOption) =>
    room.id !== line.room?.id &&
    room.free &&
    !room.is_out_of_order &&
    (!needsReadyRoom || room.housekeeping_state !== "dirty");
  const why = (room: RoomOption) =>
    room.id === line.room?.id
      ? "current room"
      : !room.free
        ? "taken"
        : room.is_out_of_order
          ? "out of order"
          : needsReadyRoom && room.housekeeping_state === "dirty"
            ? "dirty"
            : room.housekeeping_state;

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (!roomId) return setError("Choose a room.");
    startTransition(async () => {
      const result = await moveRoomAction(reservationId, { line_id: line.id, room_id: roomId, date });
      if (result.ok) onClose();
      else setError(result.error);
    });
  }

  return (
    <Dialog
      title={line.room ? `Move from room ${line.room.number}` : "Assign a room"}
      subtitle={`${line.roomType} · nights keep their price`}
      onClose={onClose}
    >
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label htmlFor="move-date" className={labelClass}>
            From the night of
          </label>
          <select
            id="move-date"
            value={date}
            onChange={(e) => {
              setDate(e.target.value);
              setRoomId(null);
            }}
            className={inputClass}
          >
            {nights.map((night) => (
              <option key={night} value={night}>
                {formatDayLong(night)}
                {night === businessDate ? " (tonight)" : ""}
              </option>
            ))}
          </select>
          {line.room && date > line.dateFrom ? (
            <p className="mt-1 text-xs text-slate-500">Earlier nights stay in room {line.room.number}.</p>
          ) : null}
        </div>
        <div>
          <label htmlFor="move-room" className={labelClass}>
            New room
          </label>
          {current && "error" in current ? (
            <FormError message={current.error} />
          ) : (
            <select
              id="move-room"
              required
              disabled={!current}
              value={roomId ?? ""}
              onChange={(e) => setRoomId(Number(e.target.value) || null)}
              className={inputClass}
            >
              <option value="">{!current ? "Loading rooms…" : rooms.some(usable) ? "Choose a room" : "No free room of this type"}</option>
              {rooms.map((room) => (
                <option key={room.id} value={room.id} disabled={!usable(room)}>
                  {room.number}
                  {room.floor ? ` · ${room.floor.name}` : ""} ({why(room)})
                </option>
              ))}
            </select>
          )}
          {needsReadyRoom ? <p className="mt-1 text-xs text-slate-500">The guest is in house: the new room must be clean or inspected.</p> : null}
        </div>
        <FormError message={error} />
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button type="button" onClick={onClose} className={secondaryButton}>
            Cancel
          </button>
          <button type="submit" disabled={pending || !roomId} className={primaryButton}>
            {pending ? "Moving…" : line.room ? "Move guest" : "Assign room"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
