"use client";

import { useState, useTransition } from "react";

import { checkOutAction } from "@/app/actions/reservations";
import { Dialog, FormError, primaryButton, secondaryButton } from "@/components/ui/dialog";
import { daysBetween, formatDayLong, formatMoney, nightsLabel } from "@/lib/dates";

export type CheckOutSummary = {
  id: number;
  name: string;
  guest: string;
  rooms: string[];
  arrival: string;
  departure: string;
  amount: number | null;
  currency: string;
};

type Props = { stay: CheckOutSummary; businessDate: string; onClose: () => void };

export function CheckOutDialog({ stay, businessDate, onClose }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const early = daysBetween(businessDate, stay.departure);
  // Odoo ends an early stay today, but never before the first night.
  const released = early > 0 ? Math.min(early, daysBetween(stay.arrival, stay.departure) - 1) : 0;

  function confirm() {
    setError(null);
    startTransition(async () => {
      const result = await checkOutAction(stay.id);
      if (result.ok) onClose();
      else setError(result.error);
    });
  }

  return (
    <Dialog title="Check out" subtitle={`${stay.name} · ${stay.guest}`} onClose={onClose}>
      <div className="space-y-4">
        <dl className="grid grid-cols-2 gap-3 rounded-xl border border-slate-200 p-3 text-sm">
          <div>
            <dt className="text-slate-500">Room{stay.rooms.length === 1 ? "" : "s"}</dt>
            <dd className="font-medium text-slate-900">{stay.rooms.join(", ") || "—"}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Departure</dt>
            <dd className="font-medium text-slate-900">{formatDayLong(stay.departure)}</dd>
          </div>
          <div className="col-span-2">
            <dt className="text-slate-500">Room charges</dt>
            <dd className="font-medium text-slate-900 tabular-nums">{formatMoney(stay.amount, stay.currency)}</dd>
          </div>
        </dl>
        {released > 0 ? (
          <p className="rounded-lg bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">
            Early departure: the stay ends today and the remaining {nightsLabel(released)} are released.
          </p>
        ) : null}
        <p className="text-sm text-slate-600">
          The room{stay.rooms.length === 1 ? "" : "s"} will be marked dirty for housekeeping. Payment is settled on the
          folio (coming with the folio module).
        </p>
        <FormError message={error} />
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button type="button" onClick={onClose} className={secondaryButton}>
            Cancel
          </button>
          <button type="button" onClick={confirm} disabled={pending} className={primaryButton}>
            {pending ? "Checking out…" : "Check out"}
          </button>
        </div>
      </div>
    </Dialog>
  );
}
