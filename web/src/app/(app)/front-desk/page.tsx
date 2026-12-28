import Link from "next/link";
import { Suspense } from "react";

import { AutoRefresh } from "@/app/(app)/rooms/auto-refresh";
import { EmptyState, ListSkeleton, NoProperty } from "@/components/reservations/empty-state";
import { StateBadge } from "@/components/reservations/state-badge";
import { StayButtons } from "@/components/reservations/stay-buttons";
import { requireFrontDesk } from "@/lib/auth";
import { currentProperty } from "@/lib/current-property";
import { formatDayLong, formatMoney, formatStay, nightsLabel } from "@/lib/dates";
import { getReservations, type ReservationView } from "@/lib/hotel-api";
import type { ReservationSummary } from "@/lib/schemas";

export const metadata = { title: "Front desk" };

const TABS: { view: ReservationView; label: string; empty: string }[] = [
  { view: "arrivals", label: "Arrivals", empty: "No more arrivals today." },
  { view: "in_house", label: "In house", empty: "No guests in house." },
  { view: "departures", label: "Departures", empty: "No more departures today." },
];

export default function FrontDeskPage({ searchParams }: PageProps<"/front-desk">) {
  return (
    <div className="mx-auto max-w-6xl space-y-4 px-4 py-5 sm:px-6 sm:py-8">
      <Suspense fallback={<FrontDeskSkeleton />}>
        <FrontDesk searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function FrontDesk({ searchParams }: { searchParams: PageProps<"/front-desk">["searchParams"] }) {
  await requireFrontDesk();
  const params = await searchParams;
  const { property } = await currentProperty(params.property);
  if (!property) return <NoProperty />;
  const tab = TABS.find((t) => t.view === params.tab) ?? TABS[0];

  const lists = await Promise.all(
    TABS.map((t) => getReservations({ propertyId: property.id, view: t.view, limit: 200 })),
  );
  const counts = Object.fromEntries(TABS.map((t, i) => [t.view, lists[i].total]));
  const shown = lists[TABS.indexOf(tab)];
  const today = property.business_date;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Front desk</h1>
          <p className="text-sm text-slate-500">
            {property.name} · business date {formatDayLong(today)}
          </p>
        </div>
        <Link
          href="/reservations/new"
          className="inline-flex h-11 items-center rounded-lg bg-teal-700 px-4 text-sm font-medium text-white hover:bg-teal-800"
        >
          New reservation
        </Link>
      </div>

      <nav aria-label="Front desk lists" className="flex gap-1 rounded-xl border border-slate-200 bg-white p-1">
        {TABS.map((t) => {
          const active = t.view === tab.view;
          return (
            <Link
              key={t.view}
              href={`/front-desk?tab=${t.view}&property=${property.id}`}
              aria-current={active ? "page" : undefined}
              className={`flex min-h-11 flex-1 items-center justify-center gap-2 rounded-lg px-3 text-sm font-medium transition ${
                active ? "bg-teal-700 text-white" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {t.label}
              <span
                className={`rounded-full px-2 py-0.5 text-xs tabular-nums ${active ? "bg-white/20" : "bg-slate-100 text-slate-600"}`}
              >
                {counts[t.view]}
              </span>
            </Link>
          );
        })}
      </nav>

      {shown.reservations.length === 0 ? (
        <EmptyState>{tab.empty}</EmptyState>
      ) : (
        <ul className="space-y-2" aria-label={tab.label}>
          {shown.reservations.map((reservation) => (
            <StayRow key={reservation.id} reservation={reservation} businessDate={today} />
          ))}
        </ul>
      )}
      <AutoRefresh />
    </div>
  );
}

function StayRow({ reservation: r, businessDate }: { reservation: ReservationSummary; businessDate: string }) {
  const departingToday = r.state === "checked_in" && r.departure_date <= businessDate;
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-slate-200 bg-white p-3 sm:p-4">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <Link href={`/reservations/${r.id}`} className="font-semibold text-slate-900 hover:text-teal-700 hover:underline">
            {r.guest.name}
          </Link>
          <StateBadge state={r.state} />
          {departingToday ? (
            <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">Due out</span>
          ) : null}
        </div>
        <p className="mt-0.5 text-sm text-slate-500">
          {r.name} · {formatStay(r.arrival_date, r.departure_date)} · {nightsLabel(r.nights)} · {r.adults} ad.
          {r.children ? ` ${r.children} ch.` : ""}
          {r.guest.phone ? ` · ${r.guest.phone}` : ""}
        </p>
      </div>
      <div className="text-sm">
        <p className="font-medium text-slate-900">
          {r.rooms.length ? `Room ${r.rooms.join(", ")}` : <span className="text-amber-700">No room yet</span>}
        </p>
        <p className="text-slate-500">{r.room_types.join(", ")}</p>
      </div>
      <p className="w-32 text-right text-sm tabular-nums text-slate-700">{formatMoney(r.amount_total, r.currency)}</p>
      <div className="flex w-full justify-end gap-2 sm:w-auto">
        <StayButtons
          size="sm"
          businessDate={businessDate}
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
    </li>
  );
}

function FrontDeskSkeleton() {
  return (
    <div className="space-y-4">
      <div className="h-12 w-60 animate-pulse rounded-lg bg-slate-200/70" />
      <div className="h-13 animate-pulse rounded-xl bg-slate-200/70" />
      <ListSkeleton />
    </div>
  );
}
