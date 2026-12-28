import "server-only";

import { redirect } from "next/navigation";

import { currentTenant } from "@/lib/current-tenant";
import { canManage, canUseFrontDesk, homePath } from "@/lib/roles";
import { getSession, type Session } from "@/lib/session";

/** The tenant and session of this request; redirects to /login when there is none. */
export async function requireSession(): Promise<{ tenant: string; session: Session }> {
  const tenant = await currentTenant();
  const session = await getSession(tenant);
  if (!session) redirect("/login");
  return { tenant, session };
}

/** Reservation screens: Housekeeping goes back to the room map (Odoo would answer 403 anyway). */
export async function requireFrontDesk(): Promise<{ tenant: string; session: Session }> {
  const result = await requireSession();
  if (!canUseFrontDesk(result.session.user.roles ?? [])) redirect("/rooms");
  return result;
}

/** Manager screens (out-of-order planning): everyone else goes to their landing page. */
export async function requireManager(): Promise<{ tenant: string; session: Session }> {
  const result = await requireSession();
  const roles = result.session.user.roles ?? [];
  if (!canManage(roles)) redirect(homePath(roles));
  return result;
}
