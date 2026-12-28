"use client";

import { useState, useTransition } from "react";

import { changeReservationState, type SimpleAction } from "@/app/actions/reservations";
import type { CheckOutSummary } from "@/components/reservations/check-out-dialog";
import { StayButtons } from "@/components/reservations/stay-buttons";
import {
  Dialog,
  FormError,
  dangerButton,
  inputClass,
  labelClass,
  primaryButton,
  secondaryButton,
} from "@/components/ui/dialog";
import { TEXT_MAX, type ReservationAction, type ReservationState } from "@/lib/schemas";

import { ChangeDatesDialog } from "./change-dates-dialog";

type Props = {
  actions: ReservationAction[];
  businessDate: string;
  stay: CheckOutSummary & { state: ReservationState };
};

const CONFIRM_TEXT: Partial<Record<SimpleAction, { title: string; body: string; button: string }>> = {
  no_show: {
    title: "Mark as no-show",
    body: "The guest did not arrive. The rooms are released for the whole stay.",
    button: "Mark no-show",
  },
  reset_to_draft: {
    title: "Back to draft",
    body: "The reservation stops holding rooms. Confirming it again prices the nights at the rates of that day.",
    button: "Back to draft",
  },
};

/** The buttons Odoo allows right now (`actions` from the API); Odoo re-checks each one. */
export function ReservationActions({ actions, businessDate, stay }: Props) {
  const [dialog, setDialog] = useState<SimpleAction | null>(null);
  const [changingDates, setChangingDates] = useState(false);
  const datesEditable = ["draft", "confirmed", "checked_in"].includes(stay.state);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function run(action: SimpleAction) {
    setError(null);
    startTransition(async () => {
      const result = await changeReservationState(stay.id, action, action === "cancel" ? reason : undefined);
      if (result.ok) {
        setDialog(null);
        setReason("");
      } else {
        setError(result.error);
      }
    });
  }

  const close = () => {
    setDialog(null);
    setError(null);
  };
  const text = dialog ? CONFIRM_TEXT[dialog] : undefined;

  return (
    <div className="flex flex-wrap gap-2">
      {actions.includes("confirm") ? (
        <button type="button" disabled={pending} onClick={() => run("confirm")} className={primaryButton}>
          Confirm
        </button>
      ) : null}
      <StayButtons stay={stay} businessDate={businessDate} />
      {datesEditable ? (
        <button type="button" onClick={() => setChangingDates(true)} className={secondaryButton}>
          Change dates
        </button>
      ) : null}
      {actions.includes("no_show") && stay.state === "confirmed" ? (
        <button type="button" onClick={() => setDialog("no_show")} className={secondaryButton}>
          No-show
        </button>
      ) : null}
      {actions.includes("reset_to_draft") ? (
        <button type="button" onClick={() => setDialog("reset_to_draft")} className={secondaryButton}>
          Back to draft
        </button>
      ) : null}
      {actions.includes("cancel") ? (
        <button type="button" onClick={() => setDialog("cancel")} className={dangerButton}>
          Cancel reservation
        </button>
      ) : null}

      {/* Errors of the Confirm button, which has no dialog. */}
      {!dialog && error ? (
        <div className="w-full">
          <FormError message={error} />
        </div>
      ) : null}

      {changingDates ? (
        <ChangeDatesDialog
          id={stay.id}
          name={stay.name}
          state={stay.state}
          arrival={stay.arrival}
          departure={stay.departure}
          businessDate={businessDate}
          currency={stay.currency}
          onClose={() => setChangingDates(false)}
        />
      ) : null}

      {dialog === "cancel" ? (
        <Dialog title="Cancel reservation" subtitle={`${stay.name} · ${stay.guest}`} onClose={close}>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              run("cancel");
            }}
          >
            <p className="text-sm text-slate-600">The rooms are released. A cancelled reservation can be put back to draft.</p>
            <div>
              <label htmlFor="cancel-reason" className={labelClass}>
                Reason (optional)
              </label>
              <input
                id="cancel-reason"
                value={reason}
                maxLength={TEXT_MAX}
                onChange={(event) => setReason(event.target.value)}
                className={inputClass}
              />
            </div>
            <FormError message={error} />
            <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <button type="button" onClick={close} className={secondaryButton}>
                Keep reservation
              </button>
              <button type="submit" disabled={pending} className={`${dangerButton} border-rose-600 bg-rose-600 text-white hover:bg-rose-700`}>
                {pending ? "Cancelling…" : "Cancel reservation"}
              </button>
            </div>
          </form>
        </Dialog>
      ) : null}

      {dialog && text ? (
        <Dialog title={text.title} subtitle={`${stay.name} · ${stay.guest}`} onClose={close}>
          <div className="space-y-4">
            <p className="text-sm text-slate-600">{text.body}</p>
            <FormError message={error} />
            <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <button type="button" onClick={close} className={secondaryButton}>
                Back
              </button>
              <button type="button" disabled={pending} onClick={() => run(dialog)} className={primaryButton}>
                {pending ? "Saving…" : text.button}
              </button>
            </div>
          </div>
        </Dialog>
      ) : null}
    </div>
  );
}
