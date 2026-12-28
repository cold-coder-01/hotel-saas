import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ChevronLeftIcon } from "@/components/icons";
import { ListSkeleton } from "@/components/reservations/empty-state";
import { StateBadge } from "@/components/reservations/state-badge";
import { FolioPanel } from "@/components/folios/folio-panel";
import { requireFrontDesk } from "@/lib/auth";
import { formatDayLong, formatMoney, formatTimestamp, nightsLabel } from "@/lib/dates";
import { getPaymentMethods, getReservation, getReservationFolios, getServices } from "@/lib/hotel-api";
import { OdooError } from "@/lib/odoo";
import { canManage } from "@/lib/roles";
import { SOURCE_LABELS, type Reservation } from "@/lib/schemas";

import { MoveRoomButton } from "./move-room";
import { ReservationActions } from "./reservation-actions";

export const metadata = { title: "Reservation" };

export default function ReservationPage({ params, searchParams }: PageProps<"/reservations/[id]">) {
  return (
    <div className="mx-auto max-w-5xl space-y-4 px-4 py-5 sm:px-6 sm:py-8">
      <Link href="/reservations" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-900">
        <ChevronLeftIcon className="h-4 w-4" /> Reservations
      </Link>
      <Suspense fallback={null}>
        <DepositNotice searchParams={searchParams} />
      </Suspense>
      <Suspense fallback={<ListSkeleton rows={4} />}>
        <ReservationDetail params={params} />
      </Suspense>
    </div>
  );
}

async function ReservationDetail({ params }: { params: PageProps<"/reservations/[id]">["params"] }) {
  await requireFrontDesk();
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  let reservation: Reservation;
  try {
    reservation = await getReservation(Number(id));
  } catch (error) {
    if (error instanceof OdooError && error.status === 404) notFound();
    throw error;
  }
  const r = reservation;
  const roomTypeByLine = new Map(r.lines.map((line) => [line.id, line]));
  const canMove = r.actions.includes("move_room");

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold text-slate-900">{r.guest.name}</h1>
            <StateBadge state={r.state} />
          </div>
          <p className="text-sm text-slate-500">
            {r.name} · {SOURCE_LABELS[r.source]}
            {r.external_ref ? ` · ref ${r.external_ref}` : ""}
          </p>
        </div>
        {/* Only the summary goes to the client: no guest ID data. */}
        <ReservationActions
          actions={r.actions}
          businessDate={r.business_date}
          stay={{
            id: r.id,
            name: r.name,
            state: r.state,
            guest: r.guest.name,
            rooms: r.rooms,
            arrival: r.arrival_date,
            departure: r.departure_date,
            amount: r.amount_total,
            currency: r.currency,
          }}
        />
      </div>

      <section className="grid gap-4 md:grid-cols-3">
        <Card title="Stay">
          <Item label="Arrival" value={formatDayLong(r.arrival_date)} />
          <Item label="Departure" value={formatDayLong(r.departure_date)} />
          <Item label="Nights" value={nightsLabel(r.nights)} />
          <Item label="Guests" value={`${r.adults} adult${r.adults === 1 ? "" : "s"}${r.children ? `, ${r.children} children` : ""}`} />
          {r.checked_in_at ? <Item label="Checked in" value={formatTimestamp(r.checked_in_at)} /> : null}
          {r.checked_out_at ? <Item label="Checked out" value={formatTimestamp(r.checked_out_at)} /> : null}
        </Card>
        <Card title="Guest">
          <Item label="Name" value={r.guest.name} />
          <Item label="Phone" value={r.guest.phone} />
          <Item label="Email" value={r.guest.email} />
          {r.agency ? <Item label="Agency" value={r.agency.name} /> : null}
        </Card>
        <Card title="Rate">
          <Item label="Rate plan" value={`${r.rate_plan.name} (${r.rate_plan.code})`} />
          <Item label="Prices" value={r.rate_plan.vat_included ? "VAT included" : "VAT excluded"} />
          <Item
            label={r.amount_fixed ? "Room charges" : "Quote today"}
            value={formatMoney(r.amount_total, r.currency)}
          />
          {!r.amount_fixed ? (
            <p className="text-xs text-slate-500">Prices are fixed when the reservation is confirmed.</p>
          ) : null}
        </Card>
      </section>

      {r.cancel_reason || r.notes ? (
        <section className="space-y-2 rounded-xl border border-slate-200 bg-white p-4 text-sm">
          {r.cancel_reason ? (
            <p>
              <span className="font-medium text-slate-700">Cancellation reason: </span>
              {r.cancel_reason}
            </p>
          ) : null}
          {r.notes ? <p className="whitespace-pre-line text-slate-700">{r.notes}</p> : null}
        </section>
      ) : null}

      <section className="space-y-2">
        <h2 className="text-sm font-semibold text-slate-700">Rooms</h2>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full min-w-[32rem] text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2.5 font-medium">Room type</th>
                <th className="px-4 py-2.5 font-medium">Room</th>
                <th className="px-4 py-2.5 font-medium">Dates</th>
                <th className="px-4 py-2.5 text-right font-medium">Amount</th>
                {canMove ? <th className="px-4 py-2.5"><span className="sr-only">Move</span></th> : null}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {r.lines.map((line) => (
                <tr key={line.id}>
                  <td className="px-4 py-2.5">{line.room_type.name}</td>
                  <td className="px-4 py-2.5">
                    {line.room ? line.room.number : <span className="text-slate-400">Assigned at check-in</span>}
                  </td>
                  <td className="px-4 py-2.5">
                    {formatDayLong(line.date_from)} → {formatDayLong(line.date_to)} · {nightsLabel(line.nights)}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">
                    {r.amount_fixed ? formatMoney(line.amount, r.currency) : "—"}
                  </td>
                  {canMove ? (
                    <td className="px-4 py-2.5 text-right">
                      <MoveRoomButton
                        reservationId={r.id}
                        state={r.state}
                        businessDate={r.business_date}
                        line={{ id: line.id, roomType: line.room_type.name, room: line.room, dateFrom: line.date_from, dateTo: line.date_to }}
                      />
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {r.nights_detail.length ? (
        <section className="space-y-2">
          <h2 className="text-sm font-semibold text-slate-700">Nightly prices</h2>
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
            <table className="w-full min-w-[24rem] text-left text-sm">
              <tbody className="divide-y divide-slate-100">
                {r.nights_detail.map((night) => (
                  <tr key={`${night.line_id}-${night.date}`}>
                    <td className="px-4 py-2">{formatDayLong(night.date)}</td>
                    <td className="px-4 py-2 text-slate-500">{roomTypeByLine.get(night.line_id)?.room_type.code}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{formatMoney(night.price, r.currency)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot className="border-t border-slate-200 font-medium">
                <tr>
                  <td className="px-4 py-2" colSpan={2}>
                    Total {r.rate_plan.vat_included ? "(VAT included)" : "(before VAT)"}
                  </td>
                  <td className="px-4 py-2 text-right tabular-nums">{formatMoney(r.amount_total, r.currency)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </section>
      ) : null}

      {r.state !== "draft" ? (
        <Suspense fallback={<ListSkeleton rows={3} />}>
          <FolioSection reservationId={r.id} />
        </Suspense>
      ) : null}
    </div>
  );
}

/** After booking: the reservation was saved but its deposit was refused (see createReservationAction). */
async function DepositNotice({ searchParams }: { searchParams: PageProps<"/reservations/[id]">["searchParams"] }) {
  const { deposit } = await searchParams;
  if (deposit !== "failed") return null;
  return (
    <p role="alert" className="rounded-lg bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">
      The reservation is booked, but the deposit was not recorded. Take it on the folio below.
    </p>
  );
}

/** Folios load separately: the stay shows while Odoo computes balances. */
async function FolioSection({ reservationId }: { reservationId: number }) {
  const { session } = await requireFrontDesk();
  const [data, paymentMethods, services] = await Promise.all([
    getReservationFolios(reservationId),
    getPaymentMethods(),
    getServices(),
  ]);
  return (
    <FolioPanel data={data} paymentMethods={paymentMethods} services={services} canManage={canManage(session.user.roles ?? [])} />
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <h2 className="mb-2 text-sm font-semibold text-slate-700">{title}</h2>
      <dl className="space-y-1.5 text-sm">{children}</dl>
    </div>
  );
}

function Item({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-right text-slate-900">{value ?? "—"}</dd>
    </div>
  );
}
