import "server-only";

import type { HotelRole } from "@/lib/roles";

export type OdooUser = {
  id: number;
  name: string;
  login: string;
  email: string | null;
  lang: string;
  tz: string | null;
  is_admin: boolean;
  /** Hotel roles with implied ones expanded. Missing in sessions created before roles existed. */
  roles?: HotelRole[];
  company: { id: number; name: string; currency: string };
};

export type LoginResponse = {
  token: string;
  expires_at: string; // UTC, "YYYY-MM-DD HH:MM:SS"
  tenant: string;
  user: OdooUser;
};

export type HealthResponse = { status: "ok"; tenant: string; odoo: string; hotel: { name: string } };

export class OdooError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

type Options = { method?: "GET" | "POST" | "PATCH" | "DELETE"; token?: string; body?: unknown };

/** Calls hotel_api for one tenant. Server-side only: the gateway key must never reach the browser. */
export async function odooFetch<T>(tenant: string, path: string, options: Options = {}): Promise<T> {
  const baseUrl = process.env.ODOO_URL;
  const gatewayKey = process.env.ODOO_GATEWAY_KEY;
  if (!baseUrl || !gatewayKey) {
    throw new Error("ODOO_URL and ODOO_GATEWAY_KEY must be set (see web/.env.example)");
  }

  const headers: Record<string, string> = {
    Accept: "application/json",
    "X-Odoo-Database": tenant,
    "X-Hotel-Gateway-Key": gatewayKey,
  };
  if (options.token) headers.Authorization = `Bearer ${options.token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(`${baseUrl}/hotel/api/v1${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      cache: "no-store",
    });
  } catch {
    throw new OdooError(503, "odoo_unreachable", "Cannot reach the hotel server");
  }

  if (!response.ok) {
    let code = response.status === 401 ? "unauthorized" : "odoo_error";
    let message = response.statusText;
    try {
      const data = await response.json();
      code = data?.error?.code ?? code;
      message = data?.error?.message ?? message;
    } catch {
      // Odoo's own 401/404 pages are not JSON
    }
    throw new OdooError(response.status, code, message);
  }
  return (await response.json()) as T;
}
