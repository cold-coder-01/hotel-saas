import { redirect } from "next/navigation";
import { Suspense } from "react";

import { logout } from "@/app/actions/auth";
import { currentTenant } from "@/lib/current-tenant";
import { OdooError, odooFetch, type OdooUser } from "@/lib/odoo";
import { getSession } from "@/lib/session";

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
    <Suspense fallback={<DashboardSkeleton />}>
      <Dashboard />
    </Suspense>
  );
}

function DashboardSkeleton() {
  return (
    <div className="min-h-screen bg-slate-50">
      <div className="h-[73px] border-b border-slate-200 bg-white" />
      <div className="mx-auto grid max-w-6xl gap-4 px-6 py-8 sm:grid-cols-2 lg:grid-cols-4">
        {KPIS.map((kpi) => (
          <div key={kpi.label} className="h-32 animate-pulse rounded-xl border border-slate-200 bg-white" />
        ))}
      </div>
    </div>
  );
}

// Reads the session cookie and calls Odoo at request time, so it streams in behind Suspense.
async function Dashboard() {
  const tenant = await currentTenant();
  const session = await getSession(tenant);
  if (!session) redirect("/login");

  // Confirms the token is still valid in Odoo and returns fresh user data.
  let user: OdooUser;
  try {
    user = (await odooFetch<{ user: OdooUser }>(tenant, "/me", { token: session.token })).user;
  } catch (error) {
    if (error instanceof OdooError && error.status === 401) redirect("/login");
    throw error;
  }

  const initials = user.name
    .split(" ")
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div>
            <p className="text-xs font-medium uppercase tracking-[0.18em] text-teal-700">Owner dashboard</p>
            <h1 className="text-lg font-semibold text-slate-900">{user.company.name}</h1>
          </div>
          <div className="flex items-center gap-4">
            <div className="hidden text-right sm:block">
              <p className="text-sm font-medium text-slate-900">{user.name}</p>
              <p className="text-xs text-slate-500">{user.login}</p>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-full bg-teal-700 text-sm font-semibold text-white">
              {initials}
            </div>
            <form action={logout}>
              <button
                type="submit"
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-700 transition hover:bg-slate-100"
              >
                Sign out
              </button>
            </form>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-8 px-6 py-8">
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
          <h2 className="font-semibold text-slate-900">Live room map</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-slate-500">
            Rooms, reservations and revenue arrive in phase 1. You are signed in to tenant{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">{tenant}</code> with currency{" "}
            {user.company.currency}.
          </p>
        </section>
      </main>
    </div>
  );
}
