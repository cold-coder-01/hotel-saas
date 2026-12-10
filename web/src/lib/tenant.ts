// Shared by proxy.ts and server code: keep this file free of server-only imports.

export const TENANT_HEADER = "x-hotel-tenant";
export const SESSION_COOKIE = "hotel_session";

// Same rule as scripts/provision_tenant.py: the subdomain is the database name.
const TENANT_RE = /^[a-z][a-z0-9]{2,29}$/;

/**
 * grandhotel.localhost:3000 -> "grandhotel" (ROOT_DOMAIN=localhost)
 * grandhotel.app.et         -> "grandhotel" (ROOT_DOMAIN=app.et)
 * app.et, www.app.et, a.b.app.et -> null
 */
export function tenantFromHost(host: string | null, rootDomain: string): string | null {
  if (!host) return null;
  const hostname = host.split(":")[0].toLowerCase();
  const root = rootDomain.toLowerCase();
  if (!hostname.endsWith(`.${root}`)) return null;
  const sub = hostname.slice(0, -(root.length + 1));
  return TENANT_RE.test(sub) ? sub : null;
}
