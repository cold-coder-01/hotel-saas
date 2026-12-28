"use client";

import { useCallback, useEffect, useState, useTransition } from "react";

import { loadFolios, type FolioData } from "@/app/actions/folios";
import { checkOutAction } from "@/app/actions/reservations";
import { PaymentForm } from "@/components/folios/payment-form";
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

const CENT = 0.005;

/** Check-out: every folio of the stay must be settled (balance due 0 after the nights still to post),
 * except folios billed to a city-ledger company, which are invoiced to it. Odoo checks it again (409). */
export function CheckOutDialog({ stay, businessDate, onClose }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<FolioData | null>(null);
  const [paying, setPaying] = useState<number | null>(null);
  const [pending, startTransition] = useTransition();
  const early = daysBetween(businessDate, stay.departure);
  // Odoo ends an early stay today, but never before the first night.
  const released = early > 0 ? Math.min(early, daysBetween(stay.arrival, stay.departure) - 1) : 0;

  const reload = useCallback(() => {
    startTransition(async () => {
      const result = await loadFolios(stay.id);
      if (result.ok) setData(result.data);
      else setError(result.error);
    });
  }, [stay.id]);

  useEffect(() => {
    reload();
  }, [reload]);

  const folios = (data?.folios.folios ?? []).filter((folio) => folio.state === "open" && folio.kind === "stay");
  const unsettled = folios.filter(
    (folio) => folio.balance_due < -CENT || (!folio.city_ledger && folio.balance_due > CENT),
  );

  function confirm() {
    setError(null);
    startTransition(async () => {
      const result = await checkOutAction(stay.id);
      if (result.ok) onClose();
      else {
        setError(result.error);
        reload();
      }
    });
  }

  return (
    <Dialog title="Check out" subtitle={`${stay.name} · ${stay.guest}`} onClose={onClose} wide>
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
        </dl>
        {released > 0 ? (
          <p className="rounded-lg bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">
            Early departure: the stay ends today and the remaining {nightsLabel(released)} are released.
          </p>
        ) : null}

        {data === null ? (
          <p className="text-sm text-slate-500">{pending ? "Loading the folios…" : ""}</p>
        ) : (
          <ul className="space-y-3" aria-label="Folios to settle">
            {folios.map((folio) => {
              const due = folio.balance_due;
              const settled = Math.abs(due) <= CENT;
              return (
                <li key={folio.id} className="rounded-xl border border-slate-200 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="font-medium text-slate-900">
                        {folio.name} · {folio.bill_to.name}
                      </p>
                      <p className="text-sm text-slate-500">
                        Total {formatMoney(folio.total + (due - folio.balance), folio.currency)} · paid{" "}
                        {formatMoney(folio.paid, folio.currency)}
                      </p>
                    </div>
                    <p
                      className={`text-sm font-semibold tabular-nums ${settled ? "text-emerald-700" : "text-slate-900"}`}
                      aria-label={`Balance due ${folio.name}`}
                    >
                      {settled ? "Settled" : due < 0 ? `Overpaid ${formatMoney(-due, folio.currency)}` : `Due ${formatMoney(due, folio.currency)}`}
                    </p>
                  </div>
                  {folio.city_ledger && due > CENT ? (
                    <p className="mt-2 text-sm text-teal-800">
                      Invoiced to {folio.bill_to.name} on the city ledger at check-out.
                    </p>
                  ) : null}
                  {due < -CENT ? (
                    <p className="mt-2 text-sm text-amber-800">A manager refunds the difference before check-out.</p>
                  ) : null}
                  {!folio.city_ledger && due > CENT ? (
                    paying === folio.id ? (
                      <div className="mt-3">
                        <PaymentForm
                          folioId={folio.id}
                          methods={data.paymentMethods}
                          currency={folio.currency}
                          amount={due}
                          onDone={() => {
                            setPaying(null);
                            reload();
                          }}
                        />
                      </div>
                    ) : (
                      <button type="button" onClick={() => setPaying(folio.id)} className={`${secondaryButton} mt-3`}>
                        Pay {formatMoney(due, folio.currency)}
                      </button>
                    )
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}

        <p className="text-sm text-slate-600">
          Check-out posts the remaining nights, issues the invoice{folios.length === 1 ? "" : "s"} and marks the room
          {stay.rooms.length === 1 ? "" : "s"} dirty for housekeeping.
        </p>
        <FormError message={error} />
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button type="button" onClick={onClose} className={secondaryButton}>
            Cancel
          </button>
          <button
            type="button"
            onClick={confirm}
            disabled={pending || data === null || unsettled.length > 0}
            className={primaryButton}
          >
            {pending ? "Working…" : "Check out"}
          </button>
        </div>
      </div>
    </Dialog>
  );
}
