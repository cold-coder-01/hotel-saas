"use client";

import { useEffect, useState, useTransition } from "react";

import { createReservationAction, findGuests, loadAvailability } from "@/app/actions/reservations";
import { FormError, inputClass, labelClass, primaryButton, secondaryButton } from "@/components/ui/dialog";
import type { PaymentMethod, PaymentMethodOption } from "@/lib/folio-schemas";
import { addDays, daysBetween, formatMoney, nightsLabel } from "@/lib/dates";
import {
  NOTES_MAX,
  RESERVATION_SOURCES,
  SOURCE_LABELS,
  TEXT_MAX,
  type AvailabilityResponse,
  type Guest,
  type ReservationSource,
} from "@/lib/schemas";

type Plan = { id: number; code: string; name: string; vat_included: boolean };

type Props = {
  propertyId: number;
  currency: string;
  businessDate: string;
  initialArrival: string;
  initialDeparture: string;
  initialRoomType?: number;
  ratePlans: Plan[];
  paymentMethods: PaymentMethodOption[];
};

type Availability = AvailabilityResponse["room_types"];

/** Phone and walk-in bookings. Guest ID data is not asked here: it is required at check-in. */
export function BookingForm(props: Props) {
  const { propertyId, currency, businessDate, ratePlans } = props;
  const [arrival, setArrival] = useState(props.initialArrival);
  const [departure, setDeparture] = useState(props.initialDeparture);
  const [adults, setAdults] = useState(1);
  const [children, setChildren] = useState(0);
  const [ratePlanId, setRatePlanId] = useState(ratePlans[0].id);
  const [source, setSource] = useState<ReservationSource>("phone");
  const [quantities, setQuantities] = useState<Record<number, number>>(
    props.initialRoomType ? { [props.initialRoomType]: 1 } : {},
  );
  const [availability, setAvailability] = useState<{ key: string; types: Availability } | { key: string; error: string } | null>(null);

  const [guestMode, setGuestMode] = useState<"search" | "new">("search");
  const [guest, setGuest] = useState<Guest | null>(null);
  const [newGuest, setNewGuest] = useState({ name: "", phone: "", email: "" });
  const [externalRef, setExternalRef] = useState("");
  const [notes, setNotes] = useState("");
  const [confirm, setConfirm] = useState(true);
  const [depositAmount, setDepositAmount] = useState("");
  const [depositMethod, setDepositMethod] = useState<PaymentMethod>(props.paymentMethods[0]?.code ?? "cash");
  const [depositReference, setDepositReference] = useState("");
  const depositNeedsReference = depositMethod !== "cash";
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  const nights = daysBetween(arrival, departure);
  const validDates = nights > 0 && arrival >= businessDate;
  const key = `${arrival}|${departure}|${ratePlanId}`;

  // Availability and prices follow the dates and the rate plan.
  useEffect(() => {
    if (!validDates) return;
    let active = true;
    const timer = window.setTimeout(() => {
      loadAvailability({ propertyId, arrival, departure, ratePlanId }).then((result) => {
        if (!active) return;
        setAvailability(result.ok ? { key, types: result.data.room_types } : { key, error: result.error });
      });
    }, 250);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [propertyId, arrival, departure, ratePlanId, validDates, key]);

  const current = availability?.key === key ? availability : null;
  const types = current && "types" in current ? current.types : [];
  const chosen = types
    .map((type) => ({ type, quantity: Math.min(quantities[type.id] ?? 0, Math.max(type.available, 0)) }))
    .filter((item) => item.quantity > 0);
  const total = chosen.every((item) => item.type.total_price !== null)
    ? chosen.reduce((sum, item) => sum + (item.type.total_price ?? 0) * item.quantity, 0)
    : null;
  const capacity = chosen.reduce(
    (sum, item) => ({ adults: sum.adults + item.type.max_adults * item.quantity, children: sum.children + item.type.max_children * item.quantity }),
    { adults: 0, children: 0 },
  );
  const plan = ratePlans.find((p) => p.id === ratePlanId);

  function changeArrival(value: string) {
    setArrival(value);
    if (value && daysBetween(value, departure) <= 0) setDeparture(addDays(value, 1));
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (!validDates) return setError("Departure must be after arrival, and arrival can't be in the past.");
    if (chosen.length === 0) return setError("Choose at least one room.");
    if (guestMode === "search" && !guest) return setError("Find the guest, or enter a new one.");
    startTransition(async () => {
      const result = await createReservationAction({
        property_id: propertyId,
        arrival_date: arrival,
        departure_date: departure,
        adults,
        children,
        rate_plan_id: ratePlanId,
        source,
        ...(guestMode === "search" && guest
          ? { guest_id: guest.id }
          : { guest: { name: newGuest.name, phone: newGuest.phone, email: newGuest.email } }),
        rooms: chosen.map((item) => ({ room_type_id: item.type.id, quantity: item.quantity })),
        external_ref: externalRef,
        notes,
        confirm,
        ...(confirm && Number(depositAmount) > 0
          ? {
              deposit: {
                method: depositMethod,
                amount: Number(depositAmount),
                ...(depositNeedsReference ? { reference: depositReference } : {}),
              },
            }
          : {}),
      });
      // On success the action redirects to the new reservation.
      if (result && !result.ok) setError(result.error);
    });
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <section className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-3">
        <div>
          <label htmlFor="arrival" className={labelClass}>
            Arrival
          </label>
          <input
            id="arrival"
            type="date"
            required
            min={businessDate}
            value={arrival}
            onChange={(e) => changeArrival(e.target.value)}
            className={inputClass}
          />
        </div>
        <div>
          <label htmlFor="departure" className={labelClass}>
            Departure <span className="font-normal text-slate-500">· {nights > 0 ? nightsLabel(nights) : "—"}</span>
          </label>
          <input
            id="departure"
            type="date"
            required
            min={addDays(arrival, 1)}
            value={departure}
            onChange={(e) => setDeparture(e.target.value)}
            className={inputClass}
          />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="adults" className={labelClass}>
              Adults
            </label>
            <input
              id="adults"
              type="number"
              min={1}
              max={50}
              required
              value={adults}
              onChange={(e) => setAdults(Math.max(1, Number(e.target.value) || 1))}
              className={inputClass}
            />
          </div>
          <div>
            <label htmlFor="children" className={labelClass}>
              Children
            </label>
            <input
              id="children"
              type="number"
              min={0}
              max={50}
              value={children}
              onChange={(e) => setChildren(Math.max(0, Number(e.target.value) || 0))}
              className={inputClass}
            />
          </div>
        </div>
        <div>
          <label htmlFor="rate-plan" className={labelClass}>
            Rate plan
          </label>
          <select id="rate-plan" value={ratePlanId} onChange={(e) => setRatePlanId(Number(e.target.value))} className={inputClass}>
            {ratePlans.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.code})
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="source" className={labelClass}>
            Source
          </label>
          <select id="source" value={source} onChange={(e) => setSource(e.target.value as ReservationSource)} className={inputClass}>
            {RESERVATION_SOURCES.map((s) => (
              <option key={s} value={s}>
                {SOURCE_LABELS[s]}
              </option>
            ))}
          </select>
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold text-slate-700">
          Rooms{" "}
          <span className="font-normal text-slate-500">
            · prices for the whole stay, {plan?.vat_included ? "VAT included" : "before VAT"}
          </span>
        </h2>
        {!validDates ? (
          <p className="rounded-xl border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
            Choose an arrival from today and a later departure.
          </p>
        ) : current && "error" in current ? (
          <FormError message={current.error} />
        ) : !current ? (
          <div className="h-32 animate-pulse rounded-xl bg-slate-200/70" aria-label="Loading availability" />
        ) : (
          <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
            {types.map((type) => {
              const quantity = Math.min(quantities[type.id] ?? 0, Math.max(type.available, 0));
              const soldOut = type.available <= 0;
              return (
                <li key={type.id} className="flex flex-wrap items-center gap-3 p-3 sm:p-4">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-slate-900">{type.name}</p>
                    <p className="text-xs text-slate-500">
                      Up to {type.max_adults} adults{type.max_children ? `, ${type.max_children} children` : ""} ·{" "}
                      <span className={soldOut ? "font-medium text-rose-700" : ""}>
                        {soldOut ? "sold out" : `${type.available} left`}
                      </span>
                    </p>
                  </div>
                  <p className="w-36 text-right text-sm tabular-nums text-slate-700">
                    {type.total_price === null ? "No price" : formatMoney(type.total_price, currency)}
                  </p>
                  <div className="flex items-center gap-1" role="group" aria-label={`${type.name} rooms`}>
                    <button
                      type="button"
                      aria-label={`One ${type.name} room less`}
                      disabled={quantity === 0}
                      onClick={() => setQuantities({ ...quantities, [type.id]: quantity - 1 })}
                      className={`${secondaryButton} w-11 px-0`}
                    >
                      −
                    </button>
                    <span className="w-8 text-center tabular-nums" aria-live="polite">
                      {quantity}
                    </span>
                    <button
                      type="button"
                      aria-label={`One ${type.name} room more`}
                      disabled={soldOut || quantity >= type.available || type.total_price === null}
                      onClick={() => setQuantities({ ...quantities, [type.id]: quantity + 1 })}
                      className={`${secondaryButton} w-11 px-0`}
                    >
                      +
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        {chosen.length && (adults > capacity.adults || children > capacity.children) ? (
          <p className="text-sm text-amber-700">
            These rooms take {capacity.adults} adults and {capacity.children} children: add a room or change the guests.
          </p>
        ) : null}
      </section>

      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-slate-700">Guest</h2>
          <div className="flex gap-1 rounded-lg bg-slate-100 p-1 text-sm">
            {(["search", "new"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                aria-pressed={guestMode === mode}
                onClick={() => setGuestMode(mode)}
                className={`rounded-md px-3 py-1.5 font-medium ${guestMode === mode ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"}`}
              >
                {mode === "search" ? "Existing guest" : "New guest"}
              </button>
            ))}
          </div>
        </div>
        {guestMode === "search" ? (
          <GuestSearch selected={guest} onSelect={setGuest} />
        ) : (
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="guest-name" className={labelClass}>
                Full name
              </label>
              <input
                id="guest-name"
                required
                minLength={2}
                maxLength={TEXT_MAX}
                value={newGuest.name}
                onChange={(e) => setNewGuest({ ...newGuest, name: e.target.value })}
                className={inputClass}
              />
            </div>
            <div>
              <label htmlFor="guest-phone" className={labelClass}>
                Phone
              </label>
              <input
                id="guest-phone"
                type="tel"
                maxLength={TEXT_MAX}
                placeholder="+251 9…"
                value={newGuest.phone}
                onChange={(e) => setNewGuest({ ...newGuest, phone: e.target.value })}
                className={inputClass}
              />
            </div>
            <div>
              <label htmlFor="guest-email" className={labelClass}>
                Email
              </label>
              <input
                id="guest-email"
                type="email"
                maxLength={TEXT_MAX}
                value={newGuest.email}
                onChange={(e) => setNewGuest({ ...newGuest, email: e.target.value })}
                className={inputClass}
              />
            </div>
          </div>
        )}
        <p className="text-xs text-slate-500">The guest&apos;s ID is recorded at check-in.</p>
      </section>

      <section className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="external-ref" className={labelClass}>
            External reference <span className="font-normal text-slate-500">(optional)</span>
          </label>
          <input
            id="external-ref"
            maxLength={TEXT_MAX}
            value={externalRef}
            onChange={(e) => setExternalRef(e.target.value)}
            placeholder="OTA or company booking number"
            className={inputClass}
          />
        </div>
        <div>
          <label htmlFor="notes" className={labelClass}>
            Notes <span className="font-normal text-slate-500">(optional)</span>
          </label>
          <textarea
            id="notes"
            maxLength={NOTES_MAX}
            rows={2}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className={`${inputClass} h-auto py-2`}
          />
        </div>
      </section>

      {confirm ? (
        <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" aria-label="Deposit">
          <h2 className="text-sm font-semibold text-slate-700">
            Deposit <span className="font-normal text-slate-500">(optional)</span>
          </h2>
          <div className="flex flex-wrap gap-2">
            {props.paymentMethods.map((m) => (
              <button
                key={m.code}
                type="button"
                aria-pressed={depositMethod === m.code}
                onClick={() => setDepositMethod(m.code)}
                className={`h-10 rounded-lg border px-3 text-sm font-medium ${
                  depositMethod === m.code ? "border-teal-700 bg-teal-50 text-teal-800" : "border-slate-300 text-slate-700"
                }`}
              >
                {m.name}
              </button>
            ))}
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="deposit-amount" className={labelClass}>
                Amount ({currency})
              </label>
              <input
                id="deposit-amount"
                type="number"
                inputMode="decimal"
                min="0"
                step="0.01"
                value={depositAmount}
                onChange={(e) => setDepositAmount(e.target.value)}
                className={`${inputClass} tabular-nums`}
              />
            </div>
            {depositNeedsReference ? (
              <div>
                <label htmlFor="deposit-reference" className={labelClass}>
                  Transaction reference
                </label>
                <input
                  id="deposit-reference"
                  maxLength={200}
                  value={depositReference}
                  onChange={(e) => setDepositReference(e.target.value)}
                  className={inputClass}
                />
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      <FormError message={error} />

      <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={confirm}
            onChange={(e) => setConfirm(e.target.checked)}
            className="h-5 w-5 rounded border-slate-300 accent-teal-700"
          />
          Confirm now (holds the rooms and fixes the prices)
        </label>
        <div className="flex items-center justify-end gap-4">
          <p className="text-sm text-slate-600">
            Total <span className="font-semibold text-slate-900 tabular-nums">{formatMoney(chosen.length ? total : 0, currency)}</span>
          </p>
          <button type="submit" disabled={pending} className={primaryButton}>
            {pending ? "Saving…" : confirm ? "Book" : "Save draft"}
          </button>
        </div>
      </div>
    </form>
  );
}

function GuestSearch({ selected, onSelect }: { selected: Guest | null; onSelect: (guest: Guest | null) => void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<{ q: string; guests: Guest[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const text = q.trim();
    if (text.length < 2) return;
    let active = true;
    const timer = window.setTimeout(() => {
      findGuests(text).then((result) => {
        if (!active) return;
        if (result.ok) {
          setResults({ q: text, guests: result.data });
          setError(null);
        } else {
          setError(result.error);
        }
      });
    }, 250);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [q]);

  if (selected) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-lg border border-teal-200 bg-teal-50 p-3">
        <div>
          <p className="font-medium text-slate-900">{selected.name}</p>
          <p className="text-sm text-slate-600">{[selected.phone, selected.email].filter(Boolean).join(" · ") || "No contact details"}</p>
        </div>
        <button type="button" onClick={() => onSelect(null)} className={secondaryButton}>
          Change
        </button>
      </div>
    );
  }

  const shown = results && results.q === q.trim() ? results.guests : null;
  return (
    <div className="space-y-2">
      <label htmlFor="guest-search" className="sr-only">
        Search guests
      </label>
      <input
        id="guest-search"
        type="search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Name or phone (at least 2 characters)"
        className={inputClass}
      />
      <FormError message={error} />
      {shown ? (
        shown.length ? (
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
            {shown.map((g) => (
              <li key={g.id}>
                <button type="button" onClick={() => onSelect(g)} className="w-full px-3 py-2.5 text-left hover:bg-slate-50">
                  <span className="font-medium text-slate-900">{g.name}</span>
                  <span className="ml-2 text-sm text-slate-500">{[g.phone, g.email].filter(Boolean).join(" · ")}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-slate-500">No guest found. Use “New guest”.</p>
        )
      ) : null}
    </div>
  );
}
