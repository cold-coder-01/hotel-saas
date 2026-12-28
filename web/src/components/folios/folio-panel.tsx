"use client";

import { useState, useTransition } from "react";

import {
  addChargeAction,
  billToCompanyAction,
  findBillTo,
  routeRoomChargesAction,
  splitAction,
  transferAction,
  voidAction,
} from "@/app/actions/folios";
import {
  Dialog,
  FormError,
  dangerButton,
  inputClass,
  labelClass,
  primaryButton,
  secondaryButton,
} from "@/components/ui/dialog";
import { formatDayLong, formatMoney } from "@/lib/dates";
import type {
  BillToPartner,
  Folio,
  FolioLine,
  PaymentMethodOption,
  ReservationFolios,
  Service,
} from "@/lib/folio-schemas";

import { PaymentForm } from "./payment-form";

type Props = {
  data: ReservationFolios;
  paymentMethods: PaymentMethodOption[];
  services: Service[];
  canManage: boolean;
};

type Open =
  | { kind: "charge"; folio: Folio }
  | { kind: "payment"; folio: Folio }
  | { kind: "refund"; folio: Folio }
  | { kind: "line"; folio: Folio; line: FolioLine }
  | { kind: "bill_to" }
  | null;

const editable = (state: string) => state === "confirmed" || state === "checked_in";

/** The stay's folios: charges by date, nights not yet posted, totals, payments, and the folio actions.
 * Odoo checks every action again (voids, refunds and master folios are Manager only). */
export function FolioPanel({ data, paymentMethods, services, canManage }: Props) {
  const [open, setOpen] = useState<Open>(null);
  const close = () => setOpen(null);
  const stayOpen = editable(data.reservation.state);
  const otherOpenFolios = (folio: Folio) =>
    [...data.folios.filter((f) => f.id !== folio.id && f.state === "open"), ...(data.room_folio && canManage ? [data.room_folio] : [])].filter(
      (f) => f.state === "open",
    );

  return (
    <section className="space-y-3" aria-label="Folios">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-700">Folios</h2>
        {stayOpen ? (
          <button type="button" onClick={() => setOpen({ kind: "bill_to" })} className={secondaryButton}>
            Bill to company
          </button>
        ) : null}
      </div>
      {data.room_folio ? (
        <p className="rounded-lg bg-slate-50 px-3.5 py-2.5 text-sm text-slate-600">
          Room charges go to master folio {data.room_folio.name} ({data.room_folio.bill_to.name}).
        </p>
      ) : null}
      {data.folios.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
          The folio opens when the reservation is confirmed.
        </p>
      ) : null}
      {data.folios.map((folio) => (
        <FolioCard
          key={folio.id}
          folio={folio}
          isRoomFolio={folio.id === data.room_folio_id}
          pending={data.pending_nights.filter((night) => night.folio_id === folio.id)}
          canManage={canManage}
          stayOpen={stayOpen}
          onOpen={setOpen}
          canRouteRooms={stayOpen && folio.state === "open" && folio.id !== data.room_folio_id}
          reservationId={data.reservation.id}
        />
      ))}

      {open?.kind === "charge" ? <ChargeDialog folio={open.folio} services={services} onClose={close} /> : null}
      {open?.kind === "payment" || open?.kind === "refund" ? (
        <Dialog
          title={open.kind === "refund" ? "Refund" : "Take payment"}
          subtitle={`${open.folio.name} · ${open.folio.bill_to.name}`}
          onClose={close}
        >
          <PaymentForm
            folioId={open.folio.id}
            methods={paymentMethods}
            currency={open.folio.currency}
            amount={open.kind === "refund" ? Math.max(-open.folio.balance, 0) : Math.max(open.folio.balance_due, 0)}
            mode={open.kind}
            onDone={close}
          />
        </Dialog>
      ) : null}
      {open?.kind === "line" ? (
        <LineDialog folio={open.folio} line={open.line} targets={otherOpenFolios(open.folio)} canManage={canManage} onClose={close} />
      ) : null}
      {open?.kind === "bill_to" ? <BillToDialog reservationId={data.reservation.id} onClose={close} /> : null}
    </section>
  );
}

type CardProps = {
  folio: Folio;
  isRoomFolio: boolean;
  pending: ReservationFolios["pending_nights"];
  canManage: boolean;
  stayOpen: boolean;
  reservationId: number;
  onOpen: (open: Open) => void;
  canRouteRooms: boolean;
};

function FolioCard({ folio, isRoomFolio, pending, canManage, stayOpen, reservationId, onOpen, canRouteRooms }: CardProps) {
  const [error, setError] = useState<string | null>(null);
  const [busy, startTransition] = useTransition();
  const isOpen = folio.state === "open";
  const pendingTotal = pending.reduce((sum, night) => sum + night.total, 0);

  function routeRooms() {
    setError(null);
    startTransition(async () => {
      const result = await routeRoomChargesAction(reservationId, folio.id);
      if (!result.ok) setError(result.error);
    });
  }

  return (
    <article className="rounded-xl border border-slate-200 bg-white" aria-label={`Folio ${folio.name}`}>
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 p-4">
        <div>
          <p className="font-medium text-slate-900">
            {folio.name} · {folio.bill_to.name}
          </p>
          <p className="text-sm text-slate-500">
            {isOpen ? "Open" : `Invoiced${folio.invoice ? ` (${folio.invoice.name})` : ""}`}
            {folio.city_ledger ? " · City ledger" : ""}
            {isRoomFolio ? " · Room charges" : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {isOpen && stayOpen ? (
            <>
              <button type="button" onClick={() => onOpen({ kind: "charge", folio })} className={secondaryButton}>
                Add charge
              </button>
              <button type="button" onClick={() => onOpen({ kind: "payment", folio })} className={primaryButton}>
                Take payment
              </button>
            </>
          ) : null}
          {isOpen && canManage && folio.paid > 0 ? (
            <button type="button" onClick={() => onOpen({ kind: "refund", folio })} className={secondaryButton}>
              Refund
            </button>
          ) : null}
          {canRouteRooms ? (
            <button type="button" onClick={routeRooms} disabled={busy} className={secondaryButton}>
              Post room nights here
            </button>
          ) : null}
          {folio.invoice ? (
            <a href={`/folios/${folio.id}/invoice`} target="_blank" rel="noopener" className={secondaryButton}>
              Print invoice
            </a>
          ) : null}
        </div>
      </header>
      <FormError message={error} />

      <div className="overflow-x-auto">
        <table className="w-full min-w-[34rem] text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-2 font-medium">Date</th>
              <th className="px-4 py-2 font-medium">Charge</th>
              <th className="px-4 py-2 text-right font-medium">Qty</th>
              <th className="px-4 py-2 text-right font-medium">Total</th>
              <th className="px-4 py-2">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {folio.lines.map((line) => (
              <tr key={line.id} className={line.voided ? "text-slate-400" : undefined}>
                <td className="px-4 py-2 whitespace-nowrap">{formatDayLong(line.date)}</td>
                <td className="px-4 py-2">
                  <span className={line.voided ? "line-through" : undefined}>{line.description}</span>
                  {line.voided ? <span className="block text-xs">Voided: {line.void_reason}</span> : null}
                  {line.transferred_from ? <span className="block text-xs text-slate-500">From {line.transferred_from}</span> : null}
                </td>
                <td className="px-4 py-2 text-right tabular-nums">{line.quantity}</td>
                <td className={`px-4 py-2 text-right tabular-nums ${line.voided ? "line-through" : ""}`}>
                  {formatMoney(line.total, folio.currency)}
                </td>
                <td className="px-4 py-2 text-right">
                  {isOpen && !line.voided ? (
                    <button
                      type="button"
                      onClick={() => onOpen({ kind: "line", folio, line })}
                      className="text-sm font-medium text-teal-700 hover:underline"
                      aria-label={`Change ${line.description}`}
                    >
                      Change
                    </button>
                  ) : null}
                </td>
              </tr>
            ))}
            {pending.map((night) => (
              <tr key={`pending-${night.date}-${night.room}`} className="text-slate-500">
                <td className="px-4 py-2 whitespace-nowrap">{formatDayLong(night.date)}</td>
                <td className="px-4 py-2">
                  {night.room ? `Room ${night.room}, ` : ""}
                  {night.room_type} <span className="text-xs">(not yet posted)</span>
                </td>
                <td className="px-4 py-2 text-right">1</td>
                <td className="px-4 py-2 text-right tabular-nums">{formatMoney(night.total, folio.currency)}</td>
                <td />
              </tr>
            ))}
            {folio.lines.length === 0 && pending.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-4 py-3 text-slate-500">
                  No charges yet.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      <div className="grid gap-4 border-t border-slate-100 p-4 sm:grid-cols-2">
        <dl className="space-y-1 text-sm">
          <Row label="Subtotal" value={formatMoney(folio.subtotal, folio.currency)} />
          <Row label="Service charge 10%" value={formatMoney(folio.service_charge, folio.currency)} />
          <Row label="VAT 15%" value={formatMoney(folio.vat, folio.currency)} />
          <Row label="Total" value={formatMoney(folio.total, folio.currency)} strong />
          <Row label="Paid" value={formatMoney(folio.paid, folio.currency)} />
          <Row label="Balance" value={formatMoney(folio.balance, folio.currency)} strong />
          {pendingTotal > 0 ? (
            <Row label="Due incl. nights not yet posted" value={formatMoney(folio.balance + pendingTotal, folio.currency)} />
          ) : null}
        </dl>
        <div className="text-sm">
          <p className="mb-1 font-medium text-slate-700">Payments</p>
          {folio.payments.length ? (
            <ul className="space-y-1">
              {folio.payments.map((payment) => (
                <li key={payment.id} className="flex justify-between gap-3">
                  <span>
                    {formatDayLong(payment.date)} · {payment.method_name}
                    {payment.kind === "refund" ? " refund" : ""}
                    {payment.reference ? ` · ${payment.reference}` : ""}
                  </span>
                  <span className="tabular-nums">
                    {payment.kind === "refund" ? "−" : ""}
                    {formatMoney(payment.amount, folio.currency)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-slate-500">None yet.</p>
          )}
        </div>
      </div>
    </article>
  );
}

function Row({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className={`flex justify-between gap-3 ${strong ? "font-medium text-slate-900" : "text-slate-600"}`}>
      <dt>{label}</dt>
      <dd className="tabular-nums">{value}</dd>
    </div>
  );
}

function ChargeDialog({ folio, services, onClose }: { folio: Folio; services: Service[]; onClose: () => void }) {
  const [serviceId, setServiceId] = useState(services[0]?.id ?? 0);
  const [price, setPrice] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const service = services.find((s) => s.id === serviceId);

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    startTransition(async () => {
      const result = await addChargeAction(folio.id, {
        product_id: serviceId,
        price_unit: Number(price),
        quantity: Number(quantity),
        ...(description.trim() ? { description } : {}),
      });
      if (result.ok) onClose();
      else setError(result.error);
    });
  }

  return (
    <Dialog title="Add charge" subtitle={`${folio.name} · ${folio.bill_to.name}`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3" aria-label="Add charge">
        <fieldset>
          <legend className={labelClass}>Service</legend>
          <div className="grid grid-cols-3 gap-2">
            {services.map((s) => (
              <button
                key={s.id}
                type="button"
                aria-pressed={serviceId === s.id}
                onClick={() => setServiceId(s.id)}
                className={`h-11 rounded-lg border px-2 text-sm font-medium ${
                  serviceId === s.id ? "border-teal-700 bg-teal-50 text-teal-800" : "border-slate-300 text-slate-700"
                }`}
              >
                {s.name}
              </button>
            ))}
          </div>
        </fieldset>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="charge-price" className={labelClass}>
              Unit price ({folio.currency})
            </label>
            <input
              id="charge-price"
              type="number"
              inputMode="decimal"
              min="0.01"
              step="0.01"
              required
              value={price}
              onChange={(e) => setPrice(e.target.value)}
              className={`${inputClass} tabular-nums`}
            />
          </div>
          <div>
            <label htmlFor="charge-qty" className={labelClass}>
              Quantity
            </label>
            <input
              id="charge-qty"
              type="number"
              inputMode="decimal"
              min="0.01"
              step="any"
              required
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className={`${inputClass} tabular-nums`}
            />
          </div>
        </div>
        <div>
          <label htmlFor="charge-description" className={labelClass}>
            Description (optional)
          </label>
          <input
            id="charge-description"
            maxLength={200}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className={inputClass}
          />
        </div>
        {service ? (
          <p className="text-xs text-slate-500">
            {service.price_included ? "Price includes" : "Added on top:"}{" "}
            {service.service_charge ? "service charge 10% and VAT 15%" : "VAT 15% (no service charge)"}.
          </p>
        ) : null}
        <FormError message={error} />
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className={secondaryButton}>
            Cancel
          </button>
          <button type="submit" disabled={pending || !serviceId} className={primaryButton}>
            {pending ? "Saving…" : "Add charge"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

type LineDialogProps = {
  folio: Folio;
  line: FolioLine;
  targets: { id: number; name: string; bill_to: { name: string }; kind: string }[];
  canManage: boolean;
  onClose: () => void;
};

function LineDialog({ folio, line, targets, canManage, onClose }: LineDialogProps) {
  const [tab, setTab] = useState<"transfer" | "split" | "void">(targets.length ? "transfer" : "split");
  const [target, setTarget] = useState(targets[0]?.id ?? 0);
  const [splitBy, setSplitBy] = useState<"amount" | "quantity">(line.quantity > 1 ? "quantity" : "amount");
  const [splitValue, setSplitValue] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function run(action: () => Promise<{ ok: boolean; error?: string }>) {
    setError(null);
    startTransition(async () => {
      const result = await action();
      if (result.ok) onClose();
      else setError(result.error ?? "Something went wrong.");
    });
  }

  const tabs: { key: typeof tab; label: string; show: boolean }[] = [
    { key: "transfer", label: "Transfer", show: targets.length > 0 },
    { key: "split", label: "Split", show: true },
    { key: "void", label: "Void", show: canManage },
  ];

  return (
    <Dialog title={line.description} subtitle={`${formatDayLong(line.date)} · ${formatMoney(line.total, folio.currency)}`} onClose={onClose}>
      <div className="space-y-4">
        <div role="tablist" className="flex gap-2">
          {tabs
            .filter((t) => t.show)
            .map((t) => (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={tab === t.key}
                onClick={() => setTab(t.key)}
                className={`h-10 rounded-lg px-3 text-sm font-medium ${tab === t.key ? "bg-teal-50 text-teal-800" : "text-slate-600"}`}
              >
                {t.label}
              </button>
            ))}
        </div>

        {tab === "transfer" ? (
          <div className="space-y-3">
            <label htmlFor="transfer-target" className={labelClass}>
              Move to folio
            </label>
            <select id="transfer-target" value={target} onChange={(e) => setTarget(Number(e.target.value))} className={inputClass}>
              {targets.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} · {t.bill_to.name}
                  {t.kind === "master" ? " (master)" : ""}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={pending || !target}
              onClick={() => run(() => transferAction(folio.id, [line.id], target))}
              className={primaryButton}
            >
              Transfer
            </button>
          </div>
        ) : null}

        {tab === "split" ? (
          <div className="space-y-3">
            <div className="flex gap-4 text-sm">
              {line.quantity > 1 ? (
                <label className="flex items-center gap-2">
                  <input type="radio" checked={splitBy === "quantity"} onChange={() => setSplitBy("quantity")} /> By quantity
                </label>
              ) : null}
              <label className="flex items-center gap-2">
                <input type="radio" checked={splitBy === "amount"} onChange={() => setSplitBy("amount")} /> By amount
              </label>
            </div>
            <label htmlFor="split-value" className={labelClass}>
              {splitBy === "quantity" ? `Quantity to split off (of ${line.quantity})` : `Amount to split off (${folio.currency}, as entered)`}
            </label>
            <input
              id="split-value"
              type="number"
              inputMode="decimal"
              min="0.01"
              step="0.01"
              value={splitValue}
              onChange={(e) => setSplitValue(e.target.value)}
              className={`${inputClass} tabular-nums`}
            />
            <button
              type="button"
              disabled={pending || !splitValue}
              onClick={() => run(() => splitAction(line.id, { [splitBy]: Number(splitValue) }))}
              className={primaryButton}
            >
              Split
            </button>
          </div>
        ) : null}

        {tab === "void" ? (
          <div className="space-y-3">
            <label htmlFor="void-reason" className={labelClass}>
              Reason
            </label>
            <input id="void-reason" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
            <p className="text-xs text-slate-500">The charge stays on the folio, struck through, with your name and the reason.</p>
            <button type="button" disabled={pending} onClick={() => run(() => voidAction(line.id, reason))} className={dangerButton}>
              Void charge
            </button>
          </div>
        ) : null}
        <FormError message={error} />
      </div>
    </Dialog>
  );
}

function BillToDialog({ reservationId, onClose }: { reservationId: number; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<BillToPartner[] | null>(null);
  const [chosen, setChosen] = useState<BillToPartner | null>(null);
  const [roomCharges, setRoomCharges] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function search(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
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
      const result = await billToCompanyAction(reservationId, chosen.id, roomCharges);
      if (result.ok) onClose();
      else setError(result.error);
    });
  }

  return (
    <Dialog title="Bill to company" subtitle="A second folio for this stay, billed to a company" onClose={onClose}>
      <div className="space-y-4">
        <form onSubmit={search} className="flex gap-2" role="search">
          <label htmlFor="bill-to-q" className="sr-only">
            Company name
          </label>
          <input id="bill-to-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Company name" className={inputClass} />
          <button type="submit" disabled={pending} className={secondaryButton}>
            Search
          </button>
        </form>
        {results ? (
          results.length ? (
            <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
              {results.map((partner) => (
                <li key={partner.id}>
                  <button
                    type="button"
                    onClick={() => setChosen(partner)}
                    aria-pressed={chosen?.id === partner.id}
                    className={`flex w-full justify-between px-3 py-2.5 text-left text-sm ${chosen?.id === partner.id ? "bg-teal-50" : ""}`}
                  >
                    <span>{partner.name}</span>
                    {partner.city_ledger ? <span className="text-xs text-teal-700">City ledger</span> : null}
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-500">No company found. Accounting adds companies in the back office.</p>
          )
        ) : null}
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={roomCharges} onChange={(e) => setRoomCharges(e.target.checked)} />
          Post the room nights to this folio (extras stay on the guest&apos;s folio)
        </label>
        <FormError message={error} />
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className={secondaryButton}>
            Cancel
          </button>
          <button type="button" onClick={create} disabled={pending || !chosen} className={primaryButton}>
            Open company folio
          </button>
        </div>
      </div>
    </Dialog>
  );
}
