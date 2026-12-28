import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { requireSession } from "@/lib/auth";
import { OdooError, odooFetch, type OdooUser } from "@/lib/odoo";
import { canSeeDashboard, homePath } from "@/lib/roles";

export const metadata = { title: "Dashboard" };

// Placeholders until phase 1 wires these to hotel_api/dashboard.
const KPIS = [
  { label: "Occupancy", hint: "Rooms sold ÷ rooms available" },
  { label: "ADR", hint: "Average daily rate" },
  { label: "RevPAR", hint: "Revenue per available room" },
  { label: "Revenue today", hint: "All outlets" },
];

export default function DashboardPage() {
  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 py-6 sm:px-6 sm:py-8">
      <div>
        <p className="text-xs font-medium uppercase tracking-[0.18em] text-teal-700">Owner dashboard</p>
        <h1 className="mt-1 text-2xl font-semibold text-slate-900">Today</h1>
      </div>
      <Suspense fallback={<DashboardSkeleton />}>
        <Dashboard />
      </Suspense>
    </div>
  );
}

function DashboardSkeleton() {
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {KPIS.map((kpi) => (
        <div key={kpi.label} className="h-32 animate-pulse rounded-xl border border-slate-200 bg-white" />
      ))}
    </div>
  );
}

// Reads the session cookie and calls Odoo at request time, so it streams in behind Suspense.
async function Dashboard() {
  const { tenant, session } = await requireSession();

  // Confirms the token is still valid in Odoo and returns fresh user data (roles included).
  let user: OdooUser;
  try {
    user = (await odooFetch<{ user: OdooUser }>(tenant, "/me", { token: session.token })).user;
  } catch (error) {
    if (error instanceof OdooError && error.status === 401) redirect("/login");
    throw error;
  }
  if (!canSeeDashboard(user.roles ?? [])) redirect(homePath(user.roles ?? []));

  return (
    <div className="space-y-8">
      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {KPIS.map((kpi) => (
          <div key={kpi.label} className="rounded-xl border border-slate-200 bg-white p-5">
            <p className="text-sm text-slate-500">{kpi.label}</p>
            <p className="mt-2 text-3xl font-semibold text-slate-300">—</p>
            <p className="mt-1 text-xs text-slate-400">{kpi.hint}</p>
          </div>
        ))}
      </section>

      <section className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center">
        <h2 className="font-semibold text-slate-900">Revenue and occupancy</h2>
        <p className="mx-auto mt-2 max-w-md text-sm text-slate-500">
          KPIs arrive with reservations and folios. Tenant{" "}
          <code className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">{tenant}</code>, currency{" "}
          {user.company.currency}. The live room map is under{" "}
          <Link href="/rooms" className="font-medium text-teal-700 hover:underline">
            Rooms
          </Link>
          .
        </p>
      </section>
    </div>
  );
}
