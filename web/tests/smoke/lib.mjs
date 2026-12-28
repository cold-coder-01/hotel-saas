// Shared harness for the smoke tests: sign in through the real /login form, load pages, call
// Server Actions the way the browser does, and call hotel_api directly to check what Odoo saved.
//
// Every page and action response is recorded; at the end the runner checks that no guest ID number
// appears in any of them. The one exception is the check-in dialog's `loadCheckIn` action, the only
// place ID data is meant to reach the browser (docs/decisions.md, decision 39).
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

if (existsSync(".env.local")) process.loadEnvFile(".env.local");

const ID_DATA_ALLOWED_IN = new Set(["loadCheckIn"]);

function required(name) {
  const value = process.env[name];
  if (!value) throw new Error(`Set ${name} (see web/.env.example)`);
  return value;
}

export function config() {
  const baseUrl = (process.env.SMOKE_BASE_URL ?? "http://localhost:3000").replace(/\/$/, "");
  const port = new URL(baseUrl).port;
  const tenantHost = process.env.SMOKE_TENANT_HOST ?? `grandhotel.localhost${port ? `:${port}` : ""}`;
  return {
    baseUrl,
    tenantHost,
    tenant: process.env.SMOKE_TENANT ?? tenantHost.split(".")[0],
    odooUrl: required("ODOO_URL"),
    gatewayKey: required("ODOO_GATEWAY_KEY"),
    users: {
      admin: { login: required("SMOKE_ADMIN_LOGIN"), password: required("SMOKE_ADMIN_PASSWORD") },
      frontDesk: { login: required("SMOKE_FRONT_DESK_LOGIN"), password: required("SMOKE_FRONT_DESK_PASSWORD") },
      housekeeping: { login: required("SMOKE_HOUSEKEEPING_LOGIN"), password: required("SMOKE_HOUSEKEEPING_PASSWORD") },
    },
  };
}

/** Server Action ids from the production build's client chunks (needs `npm run build`). */
function findActionIds() {
  const dir = join(".next", "static", "chunks");
  if (!existsSync(dir)) throw new Error("No production build: run `npm run build` and `npm start` first");
  const ids = {};
  for (const file of readdirSync(dir, { recursive: true })) {
    if (!String(file).endsWith(".js")) continue;
    const text = readFileSync(join(dir, String(file)), "utf8");
    for (const m of text.matchAll(/"([0-9a-f]{40,})"[^"]{0,200}?"([A-Za-z]+)"/g)) ids[m[2]] ??= m[1];
  }
  return ids;
}

export function createHarness() {
  const cfg = config();
  const actionIds = findActionIds();
  const recorded = []; // { label, action, text }
  const idNumbers = new Set();
  const tokens = [];
  let failures = 0;
  let passes = 0;

  const check = (label, ok, extra = "") => {
    console.log(`${ok ? "PASS" : "FAIL"}  ${label}${extra ? `  (${extra})` : ""}`);
    if (ok) passes++;
    else failures++;
    return Boolean(ok);
  };

  const fetchWeb = (path, cookie, init = {}) =>
    // Node's fetch won't send a custom Host header; proxy.ts reads X-Forwarded-Host first.
    fetch(`${cfg.baseUrl}${path}`, {
      ...init,
      redirect: "manual",
      headers: { "X-Forwarded-Host": cfg.tenantHost, ...(cookie ? { Cookie: cookie } : {}), ...(init.headers ?? {}) },
    });

  /** GET a page; returns { status, html, location }. */
  async function page(path, cookie) {
    const res = await fetchWeb(path, cookie);
    const html = await res.text();
    recorded.push({ label: `page ${path}`, action: null, text: html });
    return { status: res.status, html, location: res.headers.get("location") };
  }

  /** Sign in through the /login form (no-JS form post, as a browser without JS would). */
  async function signIn(user) {
    const loginHtml = await (await fetchWeb("/login")).text();
    const form = new FormData();
    for (const m of loginHtml.matchAll(/<input[^>]*type="hidden"[^>]*>/g)) {
      const name = m[0].match(/name="([^"]*)"/)?.[1];
      const value = m[0].match(/value="([^"]*)"/)?.[1] ?? "";
      if (name) form.append(name, value.replaceAll("&quot;", '"').replaceAll("&amp;", "&"));
    }
    form.append("login", user.login);
    form.append("password", user.password);
    const res = await fetchWeb("/login", null, { method: "POST", body: form });
    const cookie = res.headers.getSetCookie().find((c) => c.startsWith("hotel_session="))?.split(";")[0];
    return { cookie, status: res.status, location: res.headers.get("location") };
  }

  /** Call a Server Action by name; `value` is its return value (null if it redirected or failed). */
  async function action(cookie, pagePath, name, args) {
    if (!actionIds[name]) throw new Error(`Server Action ${name} not found in the build`);
    const res = await fetchWeb(pagePath, cookie, {
      method: "POST",
      headers: { "Next-Action": actionIds[name], "Content-Type": "text/plain;charset=UTF-8", Accept: "text/x-component" },
      body: JSON.stringify(args),
    });
    const text = await res.text();
    recorded.push({ label: `action ${name}`, action: name, text });
    const row = text
      .split("\n")
      .map((line) => line.replace(/^[0-9a-f]+:/, ""))
      .find((line) => line.includes('"ok":'));
    let value = null;
    try {
      value = row ? JSON.parse(row) : null;
    } catch {
      value = null;
    }
    return { status: res.status, redirect: res.headers.get("x-action-redirect"), text, value };
  }

  /** hotel_api as a user (to check what Odoo saved). */
  async function odooLogin(user) {
    const res = await odoo("/auth/login", { method: "POST", body: { login: user.login, password: user.password } });
    if (res.status !== 200) throw new Error(`hotel_api login failed for ${user.login}: ${res.status}`);
    tokens.push(res.data.token);
    return res.data.token;
  }

  async function odoo(path, { method = "GET", token, body } = {}) {
    const headers = { "X-Odoo-Database": cfg.tenant, "X-Hotel-Gateway-Key": cfg.gatewayKey, Accept: "application/json" };
    if (token) headers.Authorization = `Bearer ${token}`;
    if (body) headers["Content-Type"] = "application/json";
    const res = await fetch(`${cfg.odooUrl}/hotel/api/v1${path}`, { method, headers, body: body && JSON.stringify(body) });
    return { status: res.status, data: await res.json().catch(() => null) };
  }

  /** Watch the ID numbers of every guest with a reservation (as Front Desk, through hotel_api). */
  async function watchSeededIdNumbers() {
    const token = await odooLogin(cfg.users.frontDesk);
    const property = (await odoo("/properties", { token })).data.properties[0];
    const list = (await odoo(`/reservations?property_id=${property.id}&limit=200`, { token })).data.reservations;
    for (const r of list) watchIdNumber((await odoo(`/reservations/${r.id}`, { token })).data.reservation.guest.id_number);
  }

  /** Remember an ID number that must never show up outside the check-in dialog. */
  const watchIdNumber = (value) => value && idNumbers.add(value);

  function checkNoIdData() {
    const leaks = [];
    for (const entry of recorded) {
      if (entry.action && ID_DATA_ALLOWED_IN.has(entry.action)) continue;
      for (const number of idNumbers) if (entry.text.includes(number)) leaks.push(entry.label);
      if (/\bid_number\b/.test(entry.text)) leaks.push(`${entry.label} (id_number field)`);
    }
    check(
      `no guest ID number in ${recorded.length} page/action responses (${idNumbers.size} ID numbers watched)`,
      idNumbers.size > 0 && leaks.length === 0,
      [...new Set(leaks)].slice(0, 5).join(", "),
    );
  }

  async function close() {
    for (const token of tokens) await odoo("/auth/logout", { method: "POST", token });
  }

  return {
    cfg, check, page, signIn, action, odoo, odooLogin, watchIdNumber, watchSeededIdNumbers, checkNoIdData, close,
    stats: () => ({ passes, failures }),
  };
}

/** Errors Next.js or our pages render instead of the content. */
export function pageError(html) {
  return html.match(/.{0,80}(Something went wrong|Application error|AccessError|Unexpected response|Failed to read field).{0,80}/i)?.[0];
}

/**
 * Under partial prerendering the shell is already streamed (200) when a Suspense child calls
 * redirect() or notFound(), so Next.js sends them inside the stream.
 */
export function streamedRedirect(html) {
  return html.match(/NEXT_REDIRECT[^"\\]*/)?.[0] ?? "";
}

export const isNotFound = (html) => html.includes("NEXT_HTTP_ERROR_FALLBACK;404");

/** "Room 101, Standard, Clean, Occupied" tiles of /rooms. */
export function roomTiles(html) {
  return [...html.matchAll(/aria-label="Room (\d+), ([^,"]+), ([^,"]+), ([^"]+)"/g)].map((m) => ({
    number: m[1],
    type: m[2],
    status: m[3],
    occupancy: m[4],
  }));
}

export function addDays(iso, days) {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}
