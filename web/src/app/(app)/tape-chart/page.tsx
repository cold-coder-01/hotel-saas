import Link from "next/link";
import { Suspense } from "react";

import { AutoRefresh } from "@/app/(app)/rooms/auto-refresh";
import { ChevronLeftIcon, ChevronRightIcon } from "@/components/icons";
import { NoProperty } from "@/components/reservations/empty-state";
import { requireFrontDesk } from "@/lib/auth";
import { currentProperty } from "@/lib/current-property";
import { addDays, dateRange, daysBetween, formatDay, isIsoDate, weekday } from "@/lib/dates";
import { getTapeChart } from "@/lib/hotel-api";
import { STATE_LABELS, type ReservationState, type TapeChart } from "@/lib/schemas";

export const metadata = { title: "Tape chart" };

const DAYS = 14;

const STAY_STYLES: Partial<Record<ReservationState, string>> = {
  confirmed: "border-sky-400 bg-sky-100 text-sky-900 hover:bg-sky-200",
  checked_in: "border-teal-500 bg-teal-600 text-white hover:bg-teal-700",
  checked_out: "border-slate-300 bg-slate-200 text-slate-600 hover:bg-slate-300",
};

export default function TapeChartPage({ searchParams }: PageProps<"/tape-chart">) {
  return (
    <div className="space-y-4 px-4 py-5 sm:px-6 sm:py-8">
      <Suspense fallback={<div className="h-[60dvh] animate-pulse rounded-xl bg-slate-200/70" aria-hidden="true" />}>
        <TapeChartView searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function TapeChartView({ searchParams }: { searchParams: PageProps<"/tape-chart">["searchParams"] }) {
  await requireFrontDesk();
  const params = await searchParams;
  const { property } = await currentProperty(params.property);
  if (!property) return <NoProperty />;
  const today = property.business_date;
  const wanted = Array.isArray(params.from) ? params.from[0] : params.from;
  const from = isIsoDate(wanted) && Math.abs(daysBetween(today, wanted)) <= 730 ? wanted : today;
  const to = addDays(from, DAYS);
  const chart = await getTapeChart(property.id, from, to);
  const days = dateRange(from, DAYS);
  const href = (start: string) => `/tape-chart?property=${property.id}&from=${start}`;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Tape chart</h1>
          <p className="text-sm text-slate-500">
            {property.name} · {formatDay(from)} – {formatDay(addDays(to, -1))}
          </p>
        </div>
        <nav aria-label="Dates" className="flex items-center gap-1">
          <Link href={href(addDays(from, -7))} aria-label="Previous week" className="flex h-11 w-11 items-center justify-center rounded-lg border border-slate-300 bg-white text-slate-600 hover:text-slate-900">
            <ChevronLeftIcon />
          </Link>
          <Link href={href(today)} className="flex h-11 items-center rounded-lg border border-slate-300 bg-white px-4 text-sm font-medium text-slate-700 hover:text-slate-900">
            Today
          </Link>
          <Link href={href(addDays(from, 7))} aria-label="Next week" className="flex h-11 w-11 items-center justify-center rounded-lg border border-slate-300 bg-white text-slate-600 hover:text-slate-900">
            <ChevronRightIcon />
          </Link>
        </nav>
      </div>

      <Legend />

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
        <div className="min-w-[60rem]">
          <ChartHeader days={days} today={today} />
          <Rooms chart={chart} days={days} from={from} today={today} />
          <AvailabilityRows chart={chart} days={days} today={today} />
        </div>
      </div>

      <Unassigned chart={chart} />
      <AutoRefresh intervalMs={60_000} />
    </div>
  );
}

const GRID = { gridTemplateColumns: `repeat(${DAYS}, minmax(3.5rem, 1fr))` };

function dayTint(day: string, today: string): string {
  if (day === today) return "bg-teal-50/70";
  return weekday(day) === "Sat" || weekday(day) === "Sun" ? "bg-slate-50" : "";
}

function ChartHeader({ days, today }: { days: string[]; today: string }) {
  return (
    <div className="sticky top-0 z-10 flex border-b border-slate-200 bg-white text-xs">
      <div className="sticky left-0 z-10 w-28 shrink-0 border-r border-slate-200 bg-white px-3 py-2 font-medium text-slate-500">
        Room
      </div>
      <div className="grid flex-1" style={GRID}>
        {days.map((day) => (
          <div key={day} className={`border-r border-slate-100 px-1 py-2 text-center ${dayTint(day, today)}`}>
            <p className={day === today ? "font-semibold text-teal-800" : "text-slate-500"}>{weekday(day)}</p>
            <p className={`tabular-nums ${day === today ? "font-semibold text-teal-800" : "text-slate-700"}`}>{formatDay(day)}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Column span of [dateFrom, dateTo) inside the window, or null when outside it. */
function span(dateFrom: string, dateTo: string, from: string): { start: number; end: number; cutLeft: boolean; cutRight: boolean } | null {
  const start = Math.max(0, daysBetween(from, dateFrom));
  const end = Math.min(DAYS, daysBetween(from, dateTo));
  if (end <= start) return null;
  return { start, end, cutLeft: daysBetween(from, dateFrom) < 0, cutRight: daysBetween(from, dateTo) > DAYS };
}

function Rooms({ chart, days, from, today }: { chart: TapeChart; days: string[]; from: string; today: string }) {
  return (
    <div>
      {chart.rooms.map((room, index) => {
        const segments = chart.segments.filter((s) => s.room_id === room.id);
        const floorName = room.floor?.name ?? "No floor";
        const showFloor = index === 0 || chart.rooms[index - 1].floor?.name !== room.floor?.name;
        return (
          <div key={room.id}>
            {showFloor ? (
              <div className="sticky left-0 border-b border-slate-100 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-600">
                {floorName}
              </div>
            ) : null}
            <div className="flex border-b border-slate-100">
              <div className="sticky left-0 z-[5] flex w-28 shrink-0 items-baseline gap-2 border-r border-slate-200 bg-white px-3 py-2">
                <span className="font-semibold tabular-nums text-slate-900">{room.number}</span>
                <span className="text-xs text-slate-500">{room.room_type.code}</span>
              </div>
              <div className="relative grid flex-1" style={GRID}>
                {days.map((day, i) => (
                  <Link
                    key={day}
                    href={`/reservations/new?arrival=${day}&room_type=${room.room_type.id}`}
                    aria-label={`Book ${room.room_type.name} from ${formatDay(day)}`}
                    tabIndex={-1}
                    className={`min-h-11 border-r border-slate-100 hover:bg-teal-50 ${dayTint(day, today)}`}
                    style={{ gridRow: 1, gridColumn: i + 1 }}
                  />
                ))}
                {segments.map((segment) => {
                  const place = span(segment.date_from, segment.date_to, from);
                  if (!place) return null;
                  const rounded = `${place.cutLeft ? "" : "rounded-l-md"} ${place.cutRight ? "" : "rounded-r-md"}`;
                  const style = { gridRow: 1, gridColumn: `${place.start + 1} / ${place.end + 1}` };
                  if (segment.kind === "block") {
                    return (
                      <div
                        key={`b${segment.block_id}`}
                        title={`Out of order: ${segment.reason}`}
                        className={`z-[1] mx-0.5 my-1.5 flex items-center truncate border border-slate-800 px-2 text-xs font-medium text-white bg-[repeating-linear-gradient(135deg,var(--color-slate-800)_0_8px,var(--color-slate-700)_8px_16px)] ${rounded}`}
                        style={style}
                      >
                        {`Out of order · ${segment.reason}`}
                      </div>
                    );
                  }
                  const r = segment.reservation;
                  return (
                    <Link
                      key={`s${segment.line_id}`}
                      href={`/reservations/${r.id}`}
                      title={`${r.guest} · ${r.name} · ${STATE_LABELS[r.state]}`}
                      className={`z-[1] mx-0.5 my-1.5 flex items-center truncate border px-2 text-xs font-medium transition ${STAY_STYLES[r.state] ?? ""} ${rounded}`}
                      style={style}
                    >
                      {r.guest}
                    </Link>
                  );
                })}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function AvailabilityRows({ chart, days, today }: { chart: TapeChart; days: string[]; today: string }) {
  return (
    <div className="border-t-2 border-slate-200 bg-slate-50/60">
      <div className="sticky left-0 px-3 pt-2 pb-1 text-xs font-semibold text-slate-600">Rooms left to sell</div>
      {chart.availability.map(({ room_type, nights }) => {
        const byDate = new Map(nights.map((n) => [n.date, n]));
        return (
          <div key={room_type.id} className="flex border-t border-slate-100 text-xs">
            <div className="sticky left-0 w-28 shrink-0 truncate border-r border-slate-200 bg-slate-50 px-3 py-1.5 text-slate-700" title={room_type.name}>
              {room_type.code}
            </div>
            <div className="grid flex-1" style={GRID}>
              {days.map((day) => {
                const night = byDate.get(day);
                const left = night?.available ?? 0;
                return (
                  <div
                    key={day}
                    title={night ? `${night.total} rooms · ${night.booked} booked · ${night.blocked} out of order` : undefined}
                    className={`border-r border-slate-100 py-1.5 text-center tabular-nums ${dayTint(day, today)} ${
                      left <= 0 ? "font-semibold text-rose-700" : "text-slate-700"
                    }`}
                  >
                    {left}
                  </div>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Unassigned({ chart }: { chart: TapeChart }) {
  if (chart.unassigned.length === 0) return null;
  const types = new Map(chart.availability.map((a) => [a.room_type.id, a.room_type]));
  return (
    <section className="space-y-2">
      <h2 className="text-sm font-semibold text-slate-700">
        Booked without a room <span className="font-normal text-slate-500">· a room is chosen at check-in</span>
      </h2>
      <ul className="flex flex-wrap gap-2">
        {chart.unassigned.map((stay) => (
          <li key={stay.line_id}>
            <Link
              href={`/reservations/${stay.reservation.id}`}
              className={`inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-sm ${STAY_STYLES[stay.reservation.state] ?? ""}`}
            >
              <span className="font-medium">{stay.reservation.guest}</span>
              <span className="text-xs opacity-80">
                {types.get(stay.room_type_id)?.code} · {formatDay(stay.date_from)} – {formatDay(stay.date_to)}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Legend() {
  const items = [
    { label: "Confirmed", className: STAY_STYLES.confirmed },
    { label: "Checked in", className: STAY_STYLES.checked_in },
    { label: "Checked out", className: STAY_STYLES.checked_out },
    { label: "Out of order", className: "border-slate-800 bg-slate-700" },
  ];
  return (
    <ul className="flex flex-wrap gap-3 text-xs text-slate-600" aria-label="Legend">
      {items.map((item) => (
        <li key={item.label} className="flex items-center gap-1.5">
          <span className={`h-3 w-5 rounded border ${item.className}`} aria-hidden="true" />
          {item.label}
        </li>
      ))}
      <li className="text-slate-400">Tap an empty day to book that room type from that date.</li>
    </ul>
  );
}
