"use client";

import { useState } from "react";

import { primaryButton } from "@/components/ui/dialog";
import type { ReservationState } from "@/lib/schemas";

import { CheckInDialog } from "./check-in-dialog";
import { CheckOutDialog, type CheckOutSummary } from "./check-out-dialog";

type Props = {
  stay: CheckOutSummary & { state: ReservationState };
  businessDate: string;
  size?: "sm" | "md";
};

/** "Check in" / "Check out" for a reservation, with their dialogs. Odoo re-checks every rule. */
export function StayButtons({ stay, businessDate, size = "md" }: Props) {
  const [open, setOpen] = useState<"in" | "out" | null>(null);
  const canCheckIn = stay.state === "confirmed" && stay.arrival <= businessDate && businessDate < stay.departure;
  const canCheckOut = stay.state === "checked_in";
  const className = size === "sm" ? `${primaryButton} h-10 px-3` : primaryButton;

  return (
    <>
      {canCheckIn ? (
        <button type="button" onClick={() => setOpen("in")} className={className}>
          Check in
        </button>
      ) : null}
      {canCheckOut ? (
        <button type="button" onClick={() => setOpen("out")} className={className}>
          Check out
        </button>
      ) : null}
      {open === "in" ? <CheckInDialog reservationId={stay.id} onClose={() => setOpen(null)} /> : null}
      {open === "out" ? <CheckOutDialog stay={stay} businessDate={businessDate} onClose={() => setOpen(null)} /> : null}
    </>
  );
}
