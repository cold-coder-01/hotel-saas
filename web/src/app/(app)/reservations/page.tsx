import Link from "next/link";
import { Suspense } from "react";

import { PlusIcon } from "@/components/icons";
import { EmptyState, ListSkeleton, NoProperty } from "@/components/reservations/empty-state";
import { StateBadge } from "@/components/reservations/state-badge";
import { inputClass, secondaryButton } from "@/components/ui/dialog";
import { requireFrontDesk } from "@/lib/auth";
import { currentProperty } from "@/lib/current-property";
import { formatMoney, formatStay, nightsLabel } from "@/lib/dates";
import { getReservations } from "@/lib/hotel-api";
import { RESERVATION_STATES, SOURCE_LABELS, STATE_LABELS, type ReservationState } from "@/lib/schemas";

export const metadata = { title: "Reservations" };

const PAGE_SIZE = 50;

export default function ReservationsPage({ searchParams }: PageProps<"/reservations">) {
  return (
    <div className="mx-auto max-w-6xl space-y-4 px-4 py-5 sm:px-6 sm:py-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-2xl font-semibold text-slate-900">Reservations</h1>
        <Link
          href="/reservations/new"
          className="inline-flex h-11 items-center gap-2 rounded-lg bg-teal-700 px-4 text-sm font-medium text-white hover:bg-teal-800"
        >
          <PlusIcon className="h-4 w-4" /> New reservation
        </Link>
      </div>
      <Suspense fallback={<ListSkeleton rows={8} />}>
        <ReservationList searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

async function ReservationList({ searchParams }: { searchParams: PageProps<"/reservations">["searchParams"] }) {
  await requireFrontDesk();
  const params = await searchParams;
  const { property } = await currentProperty(params.property);
  if (!property) return <NoProperty />;

  const q = (first(params.q) ?? "").trim().slice(0, 100);
  const stateParam = first(params.state);
  const state = (RESERVATION_STATES as readonly string[]).includes(stateParam ?? "")
    ? (stateParam as ReservationState)
    : undefined;
  const page = Math.max(1, Number(first(params.page)) || 1);
  const { reservations, total } = await getReservations({
    propertyId: property.id,
    states: state ? [state] : undefined,
    q,
    limit: PAGE_SIZE,
    offset: (page - 1) * PAGE_SIZE,
  });
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const href = (p: number) => {
    const search = new URLSearchParams({ property: String(property.id), page: String(p) });
    if (q) search.set("q", q);
    if (state) search.set("state", state);
    return `/reservations?${search}`;
  };

  return (
    <div className="space-y-4">
      <form className="flex flex-wrap gap-2" role="search">
        <input type="hidden" name="property" value={property.id} />
        <label htmlFor="q" className="sr-only">
          Search
        </label>
        <input
          id="q"
          name="q"
          defaultValue={q}
          placeholder="Guest, phone, RES/… or reference"
          className={`${inputClass} min-w-48 flex-1`}
        />
        <label htmlFor="state" className="sr-only">
          Status
        </label>
        <select id="state" name="state" defaultValue={state ?? ""} className={`${inputClass} w-auto`}>
          <option value="">All statuses</option>
          {RESERVATION_STATES.map((s) => (
            <option key={s} value={s}>
              {STATE_LABELS[s]}
            </option>
          ))}
        </select>
        <button type="submit" className={secondaryButton}>
          Search
        </button>
      </form>

      {reservations.length === 0 ? (
        <EmptyState>{q || state ? "No reservation matches." : "No reservations yet."}</EmptyState>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Reservation</th>
                <th className="px-4 py-3 font-medium">Guest</th>
                <th className="px-4 py-3 font-medium">Stay</th>
                <th className="px-4 py-3 font-medium">Rooms</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 text-right font-medium">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {reservations.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <Link href={`/reservations/${r.id}`} className="font-medium text-teal-700 hover:underline">
                      {r.name}
                    </Link>
                    <p className="text-xs text-slate-500">{SOURCE_LABELS[r.source]}</p>
                  </td>
                  <td className="px-4 py-3">
                    <p className="text-slate-900">{r.guest.name}</p>
                    <p className="text-xs text-slate-500">{r.guest.phone ?? ""}</p>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    {formatStay(r.arrival_date, r.departure_date)}
                    <p className="text-xs text-slate-500">{nightsLabel(r.nights)}</p>
                  </td>
                  <td className="px-4 py-3">
                    {r.rooms.length ? r.rooms.join(", ") : <span className="text-slate-400">—</span>}
                    <p className="text-xs text-slate-500">{r.room_types.join(", ")}</p>
                  </td>
                  <td className="px-4 py-3">
                    <StateBadge state={r.state} />
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums whitespace-nowrap">
                    {formatMoney(r.amount_total, r.currency)}
                    {!r.amount_fixed && r.amount_total !== null ? <p className="text-xs text-slate-500">quote</p> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {pages > 1 ? (
        <nav aria-label="Pages" className="flex items-center justify-between text-sm text-slate-600">
          <span>
            {total} reservations · page {page} of {pages}
          </span>
          <span className="flex gap-2">
            {page > 1 ? (
              <Link href={href(page - 1)} className={secondaryButton}>
                Previous
              </Link>
            ) : null}
            {page < pages ? (
              <Link href={href(page + 1)} className={secondaryButton}>
                Next
              </Link>
            ) : null}
          </span>
        </nav>
      ) : null}
    </div>
  );
}
