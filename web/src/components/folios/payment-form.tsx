"use client";

import { useId, useState, useTransition } from "react";

import { refundAction, takePaymentAction } from "@/app/actions/folios";
import { FormError, inputClass, labelClass, primaryButton } from "@/components/ui/dialog";
import { REFERENCE_MAX, type PaymentMethod, type PaymentMethodOption } from "@/lib/folio-schemas";

type Props = {
  folioId: number;
  methods: PaymentMethodOption[];
  currency: string;
  /** Prefilled amount (the balance due); the cashier may change it for a part payment. */
  amount?: number;
  mode?: "payment" | "refund";
  submitLabel?: string;
  onDone: () => void;
};

/** Method buttons, amount and the transaction reference (every method except cash). */
export function PaymentForm({ folioId, methods, currency, amount, mode = "payment", submitLabel, onDone }: Props) {
  const formId = useId();
  const [method, setMethod] = useState<PaymentMethod>(methods[0]?.code ?? "cash");
  const [value, setValue] = useState(amount && amount > 0 ? amount.toFixed(2) : "");
  const [reference, setReference] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const needsReference = methods.find((m) => m.code === method)?.reference_required ?? method !== "cash";

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    const input = { method, amount: Number(value), ...(needsReference ? { reference } : {}) };
    startTransition(async () => {
      const result = await (mode === "refund" ? refundAction(folioId, input) : takePaymentAction(folioId, input));
      if (result.ok) {
        setReference("");
        onDone();
      } else {
        setError(result.error);
      }
    });
  }

  return (
    <form onSubmit={submit} className="space-y-3" aria-label={mode === "refund" ? "Refund" : "Take payment"}>
      <fieldset>
        <legend className={labelClass}>Method</legend>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {methods.map((m) => (
            <button
              key={m.code}
              type="button"
              aria-pressed={method === m.code}
              onClick={() => setMethod(m.code)}
              className={`h-11 rounded-lg border px-3 text-sm font-medium transition ${
                method === m.code
                  ? "border-teal-700 bg-teal-50 text-teal-800"
                  : "border-slate-300 bg-white text-slate-700 hover:border-slate-400"
              }`}
            >
              {m.name}
            </button>
          ))}
        </div>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={`${formId}-amount`} className={labelClass}>
            Amount ({currency})
          </label>
          <input
            id={`${formId}-amount`}
            name="amount"
            inputMode="decimal"
            type="number"
            min="0.01"
            step="0.01"
            required
            value={value}
            onChange={(event) => setValue(event.target.value)}
            className={`${inputClass} tabular-nums`}
          />
        </div>
        {needsReference ? (
          <div>
            <label htmlFor={`${formId}-reference`} className={labelClass}>
              Transaction reference
            </label>
            <input
              id={`${formId}-reference`}
              name="reference"
              required
              maxLength={REFERENCE_MAX}
              value={reference}
              onChange={(event) => setReference(event.target.value)}
              className={inputClass}
            />
          </div>
        ) : null}
      </div>
      <FormError message={error} />
      <button type="submit" disabled={pending} className={`${primaryButton} w-full sm:w-auto`}>
        {pending ? "Saving…" : (submitLabel ?? (mode === "refund" ? "Refund" : "Take payment"))}
      </button>
    </form>
  );
}
