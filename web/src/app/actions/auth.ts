"use server";

import { redirect } from "next/navigation";

import { currentTenant } from "@/lib/current-tenant";
import { OdooError, odooFetch, type LoginResponse } from "@/lib/odoo";
import { homePath } from "@/lib/roles";
import { clearSession, getSession, odooUtcToIso, setSession } from "@/lib/session";

export type LoginState = { error?: string; login?: string };

export async function login(_prev: LoginState, formData: FormData): Promise<LoginState> {
  const tenant = await currentTenant();
  const loginValue = String(formData.get("login") ?? "").trim();
  const password = String(formData.get("password") ?? "");
  if (!loginValue || !password) {
    return { error: "Enter your email and password.", login: loginValue };
  }

  let destination: string;
  try {
    const result = await odooFetch<LoginResponse>(tenant, "/auth/login", {
      method: "POST",
      body: { login: loginValue, password },
    });
    await setSession({
      tenant,
      token: result.token,
      expiresAt: odooUtcToIso(result.expires_at),
      user: result.user,
    });
    destination = homePath(result.user.roles ?? []);
  } catch (error) {
    if (error instanceof OdooError) {
      if (error.status === 401) return { error: "Wrong email or password.", login: loginValue };
      if (error.status === 404) return { error: "This hotel address is not active.", login: loginValue };
    }
    return { error: "The hotel server is not responding. Try again in a moment.", login: loginValue };
  }

  redirect(destination);
}

export async function logout() {
  const tenant = await currentTenant();
  const session = await getSession(tenant);
  if (session) {
    try {
      await odooFetch(tenant, "/auth/logout", { method: "POST", token: session.token });
    } catch {
      // the key expires on its own; logging out locally is what matters
    }
  }
  await clearSession();
  redirect("/login");
}
