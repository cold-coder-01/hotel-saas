import "server-only";

import { createCipheriv, createDecipheriv, createHash, randomBytes } from "node:crypto";
import { cookies } from "next/headers";

import type { OdooUser } from "@/lib/odoo";
import { SESSION_COOKIE } from "@/lib/tenant";

export type Session = {
  tenant: string;
  token: string; // Odoo API key, sent as Bearer
  expiresAt: string; // ISO, UTC
  user: OdooUser;
};

function key(): Buffer {
  const secret = process.env.SESSION_SECRET;
  if (!secret || secret.length < 32) {
    throw new Error("SESSION_SECRET must be set to at least 32 characters (see web/.env.example)");
  }
  return createHash("sha256").update(secret).digest();
}

// AES-256-GCM: the cookie is encrypted and tamper-proof; the browser can't read the Odoo token.
function seal(data: Session): string {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", key(), iv);
  const body = Buffer.concat([cipher.update(JSON.stringify(data), "utf8"), cipher.final()]);
  return [iv, cipher.getAuthTag(), body].map((b) => b.toString("base64url")).join(".");
}

function unseal(value: string): Session | null {
  try {
    const [iv, tag, body] = value.split(".").map((part) => Buffer.from(part, "base64url"));
    const decipher = createDecipheriv("aes-256-gcm", key(), iv);
    decipher.setAuthTag(tag);
    const json = Buffer.concat([decipher.update(body), decipher.final()]).toString("utf8");
    return JSON.parse(json) as Session;
  } catch {
    return null;
  }
}

/** Odoo returns "YYYY-MM-DD HH:MM:SS" in UTC. */
export function odooUtcToIso(value: string): string {
  return new Date(`${value.replace(" ", "T")}Z`).toISOString();
}

export async function setSession(session: Session) {
  const store = await cookies();
  store.set(SESSION_COOKIE, seal(session), {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    expires: new Date(session.expiresAt),
  });
}

/** The session for this tenant, or null if missing, tampered with, expired or from another hotel. */
export async function getSession(tenant: string): Promise<Session | null> {
  const store = await cookies();
  const raw = store.get(SESSION_COOKIE)?.value;
  if (!raw) return null;
  const session = unseal(raw);
  if (!session || session.tenant !== tenant) return null;
  if (new Date(session.expiresAt).getTime() <= Date.now()) return null;
  return session;
}

export async function clearSession() {
  const store = await cookies();
  store.delete(SESSION_COOKIE);
}
