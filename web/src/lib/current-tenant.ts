import "server-only";

import { headers } from "next/headers";
import { notFound } from "next/navigation";

import { TENANT_HEADER } from "@/lib/tenant";

/** The tenant set by proxy.ts from the request's subdomain. */
export async function currentTenant(): Promise<string> {
  const tenant = (await headers()).get(TENANT_HEADER);
  if (!tenant) notFound();
  return tenant;
}
