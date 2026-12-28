"use client";

import { useState, useTransition } from "react";

import { createRoomBlockAction, updateRoomBlockAction } from "@/app/actions/room-blocks";
import {
  Dialog,
  FormError,
  dangerButton,
  inputClass,
  labelClass,
  primaryButton,
  secondaryButton,
} from "@/components/ui/dialog";
import { addDays, daysBetween, formatDayLong, nightsLabel } from "@/lib/dates";
import { TEXT_MAX, type RoomBlock } from "@/lib/schemas";

type Props = { today: string; blocks: RoomBlock[]; rooms: { id: number; label: string }[] };

/** Dates are nights: a block from 2 Jan to 5 Jan takes the nights of 2, 3 and 4 Jan; the room is back on 5 Jan. */
export function BlocksManager({ today, blocks, rooms }: Props) {
  const [editing, setEditing] = useState<RoomBlock | null>(null);
  const [error, setError] = useState<{ id: number; message: string } | null>(null);
  const [pending, startTransition] = useTransition();

  function end(block: RoomBlock) {
    setError(null);
    // From today (current) or from its first day (planned, i.e. remove it).
    const dateTo = block.date_from < today ? today : block.date_from;
    startTransition(async () => {
      const result = await updateRoomBlockAction(block.id, { date_to: dateTo });
      if (!result.ok) setError({ id: block.id, message: result.error });
    });
  }

  return (
    <div className="space-y-6">
      <NewBlockForm today={today} rooms={rooms} />

      {blocks.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
          No room is out of order now or later.
        </p>
      ) : (
        <ul className="space-y-2" aria-label="Out-of-order periods">
          {blocks.map((block) => {
            const current = block.date_from <= today;
            return (
              <li key={block.id} className="rounded-xl border border-slate-200 bg-white p-3 sm:p-4">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-slate-900">Room {block.room.number}</span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                          current ? "bg-slate-800 text-white" : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {current ? "Out of order now" : "Planned"}
                      </span>
                    </div>
                    <p className="text-sm text-slate-600">{block.reason}</p>
                    <p className="text-sm text-slate-500">
                      {formatDayLong(block.date_from)} → back in service {formatDayLong(block.date_to)} ·{" "}
                      {nightsLabel(daysBetween(block.date_from, block.date_to))}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <button type="button" onClick={() => setEditing(block)} className={secondaryButton}>
                      Edit
                    </button>
                    <button type="button" disabled={pending} onClick={() => end(block)} className={dangerButton}>
                      {current ? "Back in service" : "Delete"}
                    </button>
                  </div>
                </div>
                {error?.id === block.id ? (
                  <div className="mt-2">
                    <FormError message={error.message} />
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}

      {editing ? <EditBlockDialog key={editing.id} block={editing} today={today} onClose={() => setEditing(null)} /> : null}
    </div>
  );
}

function NewBlockForm({ today, rooms }: { today: string; rooms: Props["rooms"] }) {
  const [roomId, setRoomId] = useState<number | "">("");
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(addDays(today, 1));
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [pending, startTransition] = useTransition();

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setSaved(false);
    if (!roomId) return setError("Choose a room.");
    startTransition(async () => {
      const result = await createRoomBlockAction({ room_id: roomId, date_from: from, date_to: to, reason });
      if (result.ok) {
        setSaved(true);
        setReason("");
      } else {
        setError(result.error);
      }
    });
  }

  return (
    <form onSubmit={submit} className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" aria-label="New out-of-order period">
      <h2 className="text-sm font-semibold text-slate-700">Take a room out of order</h2>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <label htmlFor="block-room" className={labelClass}>
            Room
          </label>
          <select id="block-room" required value={roomId} onChange={(e) => setRoomId(Number(e.target.value) || "")} className={inputClass}>
            <option value="">Choose a room</option>
            {rooms.map((room) => (
              <option key={room.id} value={room.id}>
                {room.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="block-from" className={labelClass}>
            From
          </label>
          <input
            id="block-from"
            type="date"
            required
            min={today}
            value={from}
            onChange={(e) => {
              setFrom(e.target.value);
              if (e.target.value && to <= e.target.value) setTo(addDays(e.target.value, 1));
            }}
            className={inputClass}
          />
        </div>
        <div>
          <label htmlFor="block-to" className={labelClass}>
            Back in service on
          </label>
          <input id="block-to" type="date" required min={addDays(from, 1)} value={to} onChange={(e) => setTo(e.target.value)} className={inputClass} />
        </div>
        <div>
          <label htmlFor="block-reason" className={labelClass}>
            Reason
          </label>
          <input
            id="block-reason"
            required
            maxLength={TEXT_MAX}
            value={reason}
            placeholder="e.g. Repainting"
            onChange={(e) => setReason(e.target.value)}
            className={inputClass}
          />
        </div>
      </div>
      <FormError message={error} />
      <div className="flex items-center justify-end gap-3">
        {saved ? (
          <p role="status" className="text-sm text-teal-700">
            Saved.
          </p>
        ) : null}
        <button type="submit" disabled={pending} className={primaryButton}>
          {pending ? "Saving…" : "Take out of order"}
        </button>
      </div>
    </form>
  );
}

function EditBlockDialog({ block, today, onClose }: { block: RoomBlock; today: string; onClose: () => void }) {
  const started = block.date_from <= today;
  const [from, setFrom] = useState(block.date_from);
  const [to, setTo] = useState(block.date_to);
  const [reason, setReason] = useState(block.reason);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (to <= from) return setError("The room must be out of order for at least one night.");
    const patch: { date_from?: string; date_to?: string; reason?: string } = {};
    if (from !== block.date_from) patch.date_from = from;
    if (to !== block.date_to) patch.date_to = to;
    if (reason.trim() !== block.reason) patch.reason = reason;
    if (Object.keys(patch).length === 0) return onClose();
    startTransition(async () => {
      const result = await updateRoomBlockAction(block.id, patch);
      if (result.ok) onClose();
      else setError(result.error);
    });
  }

  return (
    <Dialog title={`Room ${block.room.number}`} subtitle="Out-of-order period" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="edit-from" className={labelClass}>
              From
            </label>
            <input
              id="edit-from"
              type="date"
              required
              disabled={started}
              min={today}
              value={from}
              onChange={(e) => setFrom(e.target.value)}
              className={inputClass}
            />
            {started ? <p className="mt-1 text-xs text-slate-500">Already started.</p> : null}
          </div>
          <div>
            <label htmlFor="edit-to" className={labelClass}>
              Back in service on
            </label>
            <input
              id="edit-to"
              type="date"
              required
              min={addDays(from < today ? today : from, started ? 0 : 1)}
              value={to}
              onChange={(e) => setTo(e.target.value)}
              className={inputClass}
            />
          </div>
        </div>
        <div>
          <label htmlFor="edit-reason" className={labelClass}>
            Reason
          </label>
          <input id="edit-reason" required maxLength={TEXT_MAX} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
        </div>
        <FormError message={error} />
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button type="button" onClick={onClose} className={secondaryButton}>
            Cancel
          </button>
          <button type="submit" disabled={pending} className={primaryButton}>
            {pending ? "Saving…" : "Save"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
