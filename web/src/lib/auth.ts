import "server-only";

import { redirect } from "next/navigation";

import { currentTenant } from "@/lib/current-tenant";
import { getSession, type Session } from "@/lib/session";

/** The tenant and session of this request; redirects to /login when there is none. */
export async function requireSession(): Promise<{ tenant: string; session: Session }> {
  const tenant = await currentTenant();
  const session = await getSession(tenant);
  if (!session) redirect("/login");
  return { tenant, session };
}
