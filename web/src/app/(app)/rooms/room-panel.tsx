"use client";

import { useEffect, useState } from "react";

import { CloseIcon } from "@/components/icons";
import { formatDay } from "@/lib/dates";
import { OUT_OF_ORDER_REASON_MAX, type Room, type RoomPatch } from "@/lib/schemas";

import { HOUSEKEEPING_ORDER, OCCUPANCY_META, STATUS_META, formatChangedAt } from "./status";

type Props = {
  room: Room;
  pending: boolean;
  error: string | null;
  onChange: (patch: RoomPatch) => void;
  onClose: () => void;
};

/** Bottom sheet on phones, right-hand drawer on wider screens. */
export function RoomPanel({ room, pending, error, onChange, onClose }: Props) {
  const [reason, setReason] = useState("");
  const meta = STATUS_META[room.status];
  const changedAt = formatChangedAt(room.last_changed_at);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50">
      <button type="button" aria-label="Close" onClick={onClose} className="absolute inset-0 bg-slate-900/40" />
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="room-panel-title"
        className="absolute inset-x-0 bottom-0 max-h-[85dvh] overflow-y-auto rounded-t-2xl bg-white px-5 pt-3 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-2xl md:inset-y-0 md:left-auto md:right-0 md:max-h-none md:w-96 md:rounded-none md:pt-5"
      >
        <div className="mx-auto mb-3 h-1.5 w-10 rounded-full bg-slate-200 md:hidden" aria-hidden="true" />

        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="room-panel-title" className="text-xl font-semibold text-slate-900">
              Room {room.number}
            </h2>
            <p className="text-sm text-slate-500">
              {room.room_type.name}
              {room.floor ? ` · ${room.floor.name}` : ""} · {OCCUPANCY_META[room.occupancy].label}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close panel"
            autoFocus
            className="-mr-2 flex h-11 w-11 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <CloseIcon />
          </button>
        </div>

        <div className="mt-4 flex items-center gap-3 rounded-xl border border-slate-200 p-3">
          <span className={`flex h-10 w-10 items-center justify-center rounded-lg border ${meta.tile}`}>
            <meta.Icon />
          </span>
          <div className="min-w-0">
            <p className="font-medium text-slate-900">{meta.label}</p>
            <p className="truncate text-xs text-slate-500">
              {room.last_changed_by && changedAt
                ? `Changed by ${room.last_changed_by} at ${changedAt}`
                : meta.hint}
            </p>
          </div>
        </div>

        <h3 className="mt-6 text-sm font-semibold text-slate-700">Housekeeping</h3>
        <div className="mt-2 grid grid-cols-3 gap-2">
          {HOUSEKEEPING_ORDER.map((state) => {
            const option = STATUS_META[state];
            const current = room.housekeeping_state === state;
            return (
              <button
                key={state}
                type="button"
                disabled={pending || current}
                aria-pressed={current}
                onClick={() => onChange({ housekeeping_state: state })}
                className={`flex min-h-14 flex-col items-center justify-center gap-1 rounded-xl border text-sm font-medium transition disabled:cursor-default ${
                  current ? option.chip : "border-slate-200 bg-white text-slate-700 hover:border-slate-300"
                } ${pending && !current ? "opacity-60" : ""}`}
              >
                <option.Icon className="h-5 w-5" />
                {option.label}
              </button>
            );
          })}
        </div>

        <h3 className="mt-6 text-sm font-semibold text-slate-700">Out of order</h3>
        {room.is_out_of_order ? (
          <div className="mt-2 space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
            <p className="text-sm text-slate-700">{room.out_of_order_reason ?? "No reason given"}</p>
            {room.out_of_order_until ? (
              <p className="text-xs text-slate-500">Until {formatDay(room.out_of_order_until)}</p>
            ) : null}
            <button
              type="button"
              disabled={pending}
              onClick={() => onChange({ is_out_of_order: false })}
              className="h-11 w-full rounded-lg bg-teal-700 text-sm font-medium text-white transition hover:bg-teal-800 disabled:opacity-60"
            >
              Back in service
            </button>
          </div>
        ) : (
          <form
            className="mt-2 space-y-2"
            onSubmit={(event) => {
              event.preventDefault();
              const text = reason.trim();
              if (text) onChange({ is_out_of_order: true, out_of_order_reason: text });
            }}
          >
            <label htmlFor="ooo-reason" className="sr-only">
              Reason
            </label>
            <input
              id="ooo-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              maxLength={OUT_OF_ORDER_REASON_MAX}
              required
              placeholder="Reason, e.g. AC unit broken"
              className="h-11 w-full rounded-lg border border-slate-300 px-3 text-base text-slate-900 outline-none transition focus:border-teal-600 focus:ring-4 focus:ring-teal-600/15 sm:text-sm"
            />
            <button
              type="submit"
              disabled={pending || !reason.trim()}
              className="h-11 w-full rounded-lg border border-slate-800 text-sm font-medium text-slate-800 transition hover:bg-slate-800 hover:text-white disabled:opacity-50"
            >
              Mark out of order
            </button>
          </form>
        )}

        {error ? (
          <p role="alert" className="mt-4 rounded-lg bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700">
            {error}
          </p>
        ) : null}
      </section>
    </div>
  );
}
