import Link from "next/link";
import { Suspense } from "react";

import { NoProperty } from "@/components/reservations/empty-state";
import { requireManager } from "@/lib/auth";
import { currentProperty } from "@/lib/current-property";
import { formatDayLong, formatMoney } from "@/lib/dates";
import type { Kpis } from "@/lib/folio-schemas";
import { getDashboard } from "@/lib/hotel-api";

export const metadata = { title: "Dashboard" };

const CARDS = 4;

export default function DashboardPage({ searchParams }: PageProps<"/dashboard">) {
  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 py-6 sm:px-6 sm:py-8">
      <Suspense fallback={<DashboardSkeleton />}>
        <Dashboard searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

function DashboardSkeleton() {
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {Array.from({ length: CARDS }, (_, i) => (
        <div key={i} className="h-32 animate-pulse rounded-xl border border-slate-200 bg-white" />
      ))}
    </div>
  );
}

/** Owner and Manager. Figures come from posted folio charges (revenue before service charge and VAT):
 * a night counts once it is posted, i.e. after it ends. */
async function Dashboard({ searchParams }: { searchParams: PageProps<"/dashboard">["searchParams"] }) {
  await requireManager();
  const params = await searchParams;
  const { property } = await currentProperty(params.property);
  if (!property) return <NoProperty />;
  const data = await getDashboard(property.id);
  const money = (value: number) => formatMoney(value, data.currency);

  return (
    <div className="space-y-8">
      <div>
        <p className="text-xs font-medium uppercase tracking-[0.18em] text-teal-700">Owner dashboard</p>
        <h1 className="mt-1 text-2xl font-semibold text-slate-900">{property.name}</h1>
        <p className="text-sm text-slate-500">Business date {formatDayLong(data.business_date)}</p>
      </div>
      <Period title="Last night" kpis={data.last_night} money={money} />
      <Period title="Month to date" kpis={data.month_to_date} money={money} />
      <p className="text-sm text-slate-500">
        Revenue is before service charge and VAT, from posted folio charges. Live rooms are on the{" "}
        <Link href="/rooms" className="font-medium text-teal-700 hover:underline">
          room map
        </Link>
        .
      </p>
    </div>
  );
}

function Period({ title, kpis, money }: { title: string; kpis: Kpis; money: (value: number) => string }) {
  const range =
    kpis.date_from === kpis.date_to
      ? formatDayLong(kpis.date_from)
      : `${formatDayLong(kpis.date_from)} – ${formatDayLong(kpis.date_to)}`;
  const cards = [
    { label: "Occupancy", value: `${kpis.occupancy.toFixed(1)}%`, hint: `${kpis.rooms_sold} of ${kpis.rooms_available} room nights` },
    { label: "ADR", value: money(kpis.adr), hint: "Room revenue ÷ rooms sold" },
    { label: "RevPAR", value: money(kpis.revpar), hint: "Room revenue ÷ rooms available" },
    { label: "Revenue", value: money(kpis.total_revenue), hint: `Rooms ${money(kpis.room_revenue)}` },
  ];
  return (
    <section aria-label={title} className="space-y-3">
      <h2 className="text-sm font-semibold text-slate-700">
        {title} <span className="font-normal text-slate-500">· {range}</span>
      </h2>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map((card) => (
          <div key={card.label} className="rounded-xl border border-slate-200 bg-white p-5">
            <p className="text-sm text-slate-500">{card.label}</p>
            <p className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">{card.value}</p>
            <p className="mt-1 text-xs text-slate-500">{card.hint}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
