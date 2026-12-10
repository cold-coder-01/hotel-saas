import { Suspense } from "react";

import { currentTenant } from "@/lib/current-tenant";
import { odooFetch, type HealthResponse } from "@/lib/odoo";

import { LoginForm } from "./login-form";

export const metadata = { title: "Sign in" };

// The hotel's name depends on the request's subdomain, so it streams in behind Suspense.
async function HotelName() {
  const tenant = await currentTenant();
  let name = tenant; // unknown tenant or Odoo down: login will report the error
  try {
    name = (await odooFetch<HealthResponse>(tenant, "/health")).hotel.name;
  } catch {}
  return <>{name}</>;
}

export default function LoginPage() {
  return (
    <main className="grid min-h-screen lg:grid-cols-2">
      <section className="relative hidden flex-col justify-between overflow-hidden bg-slate-950 p-12 text-white lg:flex">
        <div className="absolute -right-24 -top-24 h-96 w-96 rounded-full bg-teal-500/20 blur-3xl" />
        <div className="absolute -bottom-32 -left-16 h-96 w-96 rounded-full bg-amber-400/10 blur-3xl" />
        <p className="relative text-sm font-medium uppercase tracking-[0.2em] text-teal-300">Hotel management</p>
        <div className="relative space-y-4">
          <h1 className="text-4xl font-semibold leading-tight">
            <Suspense fallback={<span className="text-slate-600">…</span>}>
              <HotelName />
            </Suspense>
          </h1>
          <p className="max-w-md text-slate-300">
            Rooms, reservations, guests and revenue in one place, live from the front desk to the owner&apos;s phone.
          </p>
        </div>
        <p className="relative text-xs text-slate-500">Powered by Odoo 19</p>
      </section>

      <section className="flex items-center justify-center bg-slate-50 px-6 py-12">
        <div className="w-full max-w-sm space-y-8">
          <div className="space-y-2">
            <p className="text-sm font-medium text-teal-700 lg:hidden">
              <Suspense fallback={null}>
                <HotelName />
              </Suspense>
            </p>
            <h2 className="text-2xl font-semibold text-slate-900">Welcome back</h2>
            <p className="text-sm text-slate-500">Sign in with your hotel account.</p>
          </div>
          <LoginForm />
        </div>
      </section>
    </main>
  );
}
