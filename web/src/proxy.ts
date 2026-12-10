import { NextResponse, type NextRequest } from "next/server";

import { SESSION_COOKIE, TENANT_HEADER, tenantFromHost } from "@/lib/tenant";

const PUBLIC_PATHS = new Set(["/login"]);

export function proxy(request: NextRequest) {
  // X-Forwarded-Host first: Traefik sets it in production, and Next.js keeps it on its own
  // internal requests (e.g. rendering a server action's redirect), where Host is localhost.
  // Trusting it is safe: sessions are host-scoped cookies bound to their tenant (lib/session.ts).
  const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host");
  const tenant = tenantFromHost(host, process.env.ROOT_DOMAIN ?? "localhost");
  if (!tenant) {
    return NextResponse.rewrite(new URL("/no-tenant", request.url));
  }

  // Never trust a tenant header sent by the browser: set it ourselves from the host.
  const headers = new Headers(request.headers);
  headers.set(TENANT_HEADER, tenant);

  const { pathname } = request.nextUrl;
  const hasSession = request.cookies.has(SESSION_COOKIE);
  if (!hasSession && !PUBLIC_PATHS.has(pathname)) {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  // No "/login -> /dashboard" bounce here: the proxy can only see that a cookie exists, not that
  // it is valid. An expired or other-tenant cookie would loop between the two pages.

  return NextResponse.next({ request: { headers } });
}

export const config = {
  // Everything except Next.js internals and static files.
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:png|jpg|jpeg|svg|webp|ico)$).*)"],
};
