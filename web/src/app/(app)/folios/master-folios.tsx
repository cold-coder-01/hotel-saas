"use client";

import { useState, useTransition } from "react";

import { createMasterFolioAction, findBillTo, invoiceMasterAction } from "@/app/actions/folios";
import { Dialog, FormError, inputClass, labelClass, primaryButton, secondaryButton } from "@/components/ui/dialog";
import { formatMoney } from "@/lib/dates";
import type { BillToPartner, FolioSummary } from "@/lib/folio-schemas";

type Props = { propertyId: number; folios: FolioSummary[] };

export function MasterFolios({ propertyId, folios }: Props) {
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function invoice(folio: FolioSummary) {
    setError(null);
    startTransition(async () => {
      const result = await invoiceMasterAction(folio.id);
      if (!result.ok) setError(result.error);
    });
  }

  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <button type="button" onClick={() => setCreating(true)} className={primaryButton}>
          New master folio
        </button>
      </div>
      <FormError message={error} />
      {folios.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-sm text-slate-500">
          No master folio yet.
        </p>
      ) : (
        <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
          {folios.map((folio) => (
            <li key={folio.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div>
                <p className="font-medium text-slate-900">
                  {folio.name} · {folio.bill_to.name}
                </p>
                <p className="text-sm text-slate-500">
                  {folio.note ? `${folio.note} · ` : ""}
                  Total {formatMoney(folio.total, folio.currency)} · balance {formatMoney(folio.balance, folio.currency)}
                  {folio.city_ledger ? " · City ledger" : ""}
                </p>
              </div>
              {folio.state === "open" ? (
                <button type="button" disabled={pending} onClick={() => invoice(folio)} className={secondaryButton}>
                  Invoice
                </button>
              ) : folio.invoice ? (
                <a href={`/folios/${folio.id}/invoice`} target="_blank" rel="noopener" className={secondaryButton}>
                  Print {folio.invoice.name}
                </a>
              ) : (
                <span className="text-sm text-slate-500">Closed</span>
              )}
            </li>
          ))}
        </ul>
      )}
      {creating ? <CreateDialog propertyId={propertyId} onClose={() => setCreating(false)} /> : null}
    </div>
  );
}

function CreateDialog({ propertyId, onClose }: { propertyId: number; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<BillToPartner[] | null>(null);
  const [chosen, setChosen] = useState<BillToPartner | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function search(event: React.FormEvent) {
    event.preventDefault();
    startTransition(async () => {
      const result = await findBillTo(q);
      if (result.ok) setResults(result.data);
      else setError(result.error);
    });
  }

  function create() {
    if (!chosen) return;
    setError(null);
    startTransition(async () => {
      const result = await createMasterFolioAction(propertyId, chosen.id, note);
      if (result.ok) onClose();
      else setError(result.error);
    });
  }

  return (
    <Dialog title="New master folio" subtitle="A group or company account" onClose={onClose}>
      <div className="space-y-4">
        <form onSubmit={search} className="flex gap-2" role="search">
          <label htmlFor="master-q" className="sr-only">
            Company name
          </label>
          <input id="master-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Company name" className={inputClass} />
          <button type="submit" disabled={pending} className={secondaryButton}>
            Search
          </button>
        </form>
        {results?.length ? (
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
            {results.map((partner) => (
              <li key={partner.id}>
                <button
                  type="button"
                  aria-pressed={chosen?.id === partner.id}
                  onClick={() => setChosen(partner)}
                  className={`w-full px-3 py-2.5 text-left text-sm ${chosen?.id === partner.id ? "bg-teal-50" : ""}`}
                >
                  {partner.name}
                </button>
              </li>
            ))}
          </ul>
        ) : results ? (
          <p className="text-sm text-slate-500">No company found.</p>
        ) : null}
        <div>
          <label htmlFor="master-note" className={labelClass}>
            Note (e.g. the event)
          </label>
          <input id="master-note" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} className={inputClass} />
        </div>
        <FormError message={error} />
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className={secondaryButton}>
            Cancel
          </button>
          <button type="button" onClick={create} disabled={pending || !chosen} className={primaryButton}>
            Open master folio
          </button>
        </div>
      </div>
    </Dialog>
  );
}
