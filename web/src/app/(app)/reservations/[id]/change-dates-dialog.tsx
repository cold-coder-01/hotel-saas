"use client";

import { useEffect, useState, useTransition } from "react";

import { changeStayDatesAction, previewStayDatesAction } from "@/app/actions/reservations";
import { Dialog, FormError, inputClass, labelClass, primaryButton, secondaryButton } from "@/components/ui/dialog";
import { addDays, daysBetween, formatDayLong, formatMoney, nightsLabel } from "@/lib/dates";
import type { ReservationState } from "@/lib/schemas";
import type { StayDatesPreview } from "@/lib/stay-dates";

type Props = {
  id: number;
  name: string;
  state: ReservationState;
  arrival: string;
  departure: string;
  businessDate: string;
  currency: string;
  onClose: () => void;
};

/**
 * New stay dates with a preview: on a confirmed or checked-in reservation, nights that stay keep
 * their confirmed price, added nights are priced at today's rate, removed nights are dropped.
 */
export function ChangeDatesDialog({ id, name, state, arrival: oldArrival, departure: oldDeparture, businessDate, currency, onClose }: Props) {
  const checkedIn = state === "checked_in";
  const [arrival, setArrival] = useState(oldArrival);
  const [departure, setDeparture] = useState(oldDeparture);
  const [preview, setPreview] = useState<{ key: string; data: StayDatesPreview } | { key: string; error: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  const key = `${arrival}|${departure}`;
  const unchanged = arrival === oldArrival && departure === oldDeparture;
  const valid = daysBetween(arrival, departure) > 0 && (!checkedIn || departure >= businessDate);

  useEffect(() => {
    if (unchanged || !valid) return;
    let active = true;
    const timer = window.setTimeout(() => {
      previewStayDatesAction(id, arrival, departure).then((result) => {
        if (!active) return;
        setPreview(result.ok ? { key, data: result.data } : { key, error: result.error });
      });
    }, 250);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [id, arrival, departure, key, unchanged, valid]);

  const current = preview?.key === key ? preview : null;
  const data = current && "data" in current ? current.data : null;

  function save() {
    setError(null);
    startTransition(async () => {
      const result = await changeStayDatesAction(id, arrival, departure);
      if (result.ok) onClose();
      else setError(result.error);
    });
  }

  const arrivalMin = oldArrival < businessDate ? oldArrival : businessDate;
  const departureMin = checkedIn && businessDate > addDays(arrival, 1) ? businessDate : addDays(arrival, 1);

  return (
    <Dialog title="Change dates" subtitle={name} onClose={onClose} wide>
      <div className="space-y-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="new-arrival" className={labelClass}>
              Arrival
            </label>
            <input
              id="new-arrival"
              type="date"
              required
              disabled={checkedIn}
              min={arrivalMin}
              value={arrival}
              onChange={(e) => {
                setArrival(e.target.value);
                if (e.target.value && departure <= e.target.value) setDeparture(addDays(e.target.value, 1));
              }}
              className={inputClass}
            />
            {checkedIn ? <p className="mt-1 text-xs text-slate-500">The guest is in house: only the departure can change.</p> : null}
          </div>
          <div>
            <label htmlFor="new-departure" className={labelClass}>
              Departure{" "}
              <span className="font-normal text-slate-500">· {valid ? nightsLabel(daysBetween(arrival, departure)) : "—"}</span>
            </label>
            <input
              id="new-departure"
              type="date"
              required
              min={departureMin}
              value={departure}
              onChange={(e) => setDeparture(e.target.value)}
              className={inputClass}
            />
          </div>
        </div>

        {unchanged ? (
          <p className="text-sm text-slate-500">Choose new dates to see the nights and prices.</p>
        ) : !valid ? (
          <FormError message={checkedIn ? "The departure can't be before today." : "Departure must be after arrival."} />
        ) : current && "error" in current ? (
          <FormError message={current.error} />
        ) : !data ? (
          <div className="h-24 animate-pulse rounded-xl bg-slate-100" aria-label="Loading prices" />
        ) : (
          <Preview data={data} currency={currency} />
        )}

        <FormError message={error} />
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button type="button" onClick={onClose} className={secondaryButton}>
            Cancel
          </button>
          <button type="button" onClick={save} disabled={pending || unchanged || !valid || !data} className={primaryButton}>
            {pending ? "Saving…" : "Save new dates"}
          </button>
        </div>
      </div>
    </Dialog>
  );
}

function Preview({ data, currency }: { data: StayDatesPreview; currency: string }) {
  const added = data.nights.filter((n) => n.kind === "added");
  return (
    <div className="space-y-3">
      <div className="overflow-hidden rounded-xl border border-slate-200">
        <table className="w-full text-left text-sm" aria-label="Nights after the change">
          <tbody className="divide-y divide-slate-100">
            {data.nights.map((night) => (
              <tr key={`${night.lineId}-${night.date}`}>
                <td className="px-3 py-2">{formatDayLong(night.date)}</td>
                <td className="px-3 py-2 text-slate-500">
                  {night.roomType}
                  {night.room ? ` · ${night.room}` : ""}
                </td>
                <td className="px-3 py-2">
                  {data.pricesFixed ? (
                    night.kind === "kept" ? (
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">Confirmed price</span>
                    ) : (
                      <span className="rounded-full bg-sky-100 px-2 py-0.5 text-xs text-sky-800">New night · today&apos;s rate</span>
                    )
                  ) : null}
                </td>
                <td className="px-3 py-2 text-right tabular-nums">{formatMoney(night.price, currency)}</td>
              </tr>
            ))}
            {data.removed.map((night) => (
              <tr key={`removed-${night.date}-${night.roomType}`} className="text-slate-400">
                <td className="px-3 py-2 line-through">{formatDayLong(night.date)}</td>
                <td className="px-3 py-2 line-through">{night.roomType}</td>
                <td className="px-3 py-2">
                  <span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs text-rose-700">Removed</span>
                </td>
                <td className="px-3 py-2 text-right tabular-nums line-through">{formatMoney(night.price, currency)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t border-slate-200 font-medium">
            <tr>
              <td className="px-3 py-2" colSpan={3}>
                {data.pricesFixed ? "Room charges" : "Quote (prices are fixed at confirmation)"}
                <span className="ml-2 font-normal text-slate-500">was {formatMoney(data.oldTotal, currency)}</span>
              </td>
              <td className="px-3 py-2 text-right tabular-nums">{formatMoney(data.newTotal, currency)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      {added.some((n) => n.price === null) ? (
        <p className="text-sm text-amber-700">The rate plan has no price for some new nights: Odoo will refuse the change.</p>
      ) : null}
      {data.shortages.length ? (
        <p className="text-sm text-amber-700">
          Not enough rooms left:{" "}
          {data.shortages.map((s) => `${s.roomType} on ${formatDayLong(s.date)} (${Math.max(s.available, 0)} left)`).join(", ")}.
        </p>
      ) : null}
    </div>
  );
}
