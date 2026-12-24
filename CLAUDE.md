# CLAUDE.md

Multi-tenant hotel management SaaS for medium and large Ethiopian hotels.
Odoo 19 Community is the engine and accounting back office; Next.js 16 is the daily operations UI.
Full plan: https://claude.ai/artifact/GCgXqj1oyzwhGgoFnCeY47 (architecture, data model, roadmap).

## Working rules (read first)

- **Git is manual.** Never run `git add`, `git commit`, `git push`, `git merge` or `git rebase`.
  When a change is ready, list the exact commands for the user to run, each in its own code block.
- Propose one recommended approach with the reasoning before larger changes; wait for confirmation.
- Shell commands for the user: one command per code block.
- Keep technical terms in English.

## Architecture in one minute

- **One PostgreSQL database per hotel**, cloned from `hotel_template`. Tenant name = database name = subdomain
  (`^[a-z][a-z0-9]{2,29}$`). `grandhotel.localhost:3000` → database `grandhotel`.
- **Browser → Next.js:** `web/src/proxy.ts` reads the tenant from `X-Forwarded-Host`/`Host` and sets `x-hotel-tenant`.
- **Next.js → Odoo:** server-side only (`web/src/lib/odoo.ts`), headers `X-Odoo-Database` + `X-Hotel-Gateway-Key`.
  `odoo/addons/hotel_tenant` (server-wide module, never installed) accepts the database only with the gateway key.
- **Auth:** `POST /hotel/api/v1/auth/login` returns a 12-hour Odoo API key; Next.js stores it in an AES-GCM encrypted,
  HTTP-only cookie (`web/src/lib/session.ts`) and sends it as `Authorization: Bearer`. Routes use `auth="bearer"`.
- **Finance:** accountants use the Odoo back office directly (`grandhotel.localhost:8070`), same database.

## Layout

```
odoo/addons/hotel_tenant   server-wide tenant gateway (patches odoo.http.db_filter)
odoo/addons/hotel_api      REST API v1, JSON, errors {"error": {"code", "message"}}; common.py (@api_route), serializers.py
odoo/addons/hotel_base     properties, floors, room types, rooms, amenities, rate plans; hotel groups
odoo/config/odoo.conf      dbfilter=^%d$, list_db=False, hotel_gateway_key
web/                       Next.js 16 app (App Router, TypeScript, Tailwind 4)
  src/app/(app)/           signed-in screens inside the app shell (sidebar; nav items in src/lib/roles.ts)
  src/lib/hotel-api.ts     typed hotel_api client (server-only), Zod schemas in src/lib/schemas.ts
infra/docker-compose.dev.yml  Postgres 16, Odoo 19, Redis 7
scripts/                   create_template.sh (+ configure_template.py: ET company, chart, fiscal year, build check),
                           provision_tenant.py, seed_demo_hotel.py (dev data)
docs/decisions.md          decision log: add a row for each architectural decision
```

## Commands

Run from the repo root unless noted.

- Start stack: `docker compose -f infra/docker-compose.dev.yml up -d --build`
- Odoo logs: `docker compose -f infra/docker-compose.dev.yml logs odoo --tail 50`
- Rebuild template after module changes: `docker compose -f infra/docker-compose.dev.yml exec odoo bash /mnt/scripts/create_template.sh --rebuild`
- Upgrade a module in one tenant: `docker compose -f infra/docker-compose.dev.yml exec odoo odoo -c /etc/odoo/odoo.conf -d grandhotel -u hotel_api --stop-after-init --no-http`
- New tenant: `docker compose -f infra/docker-compose.dev.yml exec odoo python3 /mnt/scripts/provision_tenant.py <name> --company "<Name>" --admin-login <email> --admin-password '<pw>'`
- Seed dev data (idempotent): `docker compose -f infra/docker-compose.dev.yml exec odoo python3 /mnt/scripts/seed_demo_hotel.py grandhotel`
- Module tests on a throwaway database built like the template (account + l10n_et, ET, ETB):
  `docker compose -f infra/docker-compose.dev.yml exec -e TEMPLATE_DB=hbtest odoo bash /mnt/scripts/create_template.sh --rebuild`, then
  `docker compose -f infra/docker-compose.dev.yml exec odoo odoo -c /etc/odoo/odoo.conf -d hbtest -u hotel_base,hotel_api --test-enable --test-tags /hotel_base,/hotel_api --stop-after-init --http-port=8079`
  (`--test-enable` starts HTTP, so use a free port, not `--no-http`),
  then `docker compose -f infra/docker-compose.dev.yml exec db dropdb -U odoo --force hbtest`
- `docker` is rootless Podman; `DOCKER_HOST=unix:///run/user/$(id -u)/podman/podman.sock` is set only in
  interactive shells (`~/.bashrc`). Non-interactive shells must export it, or they hit the system Docker daemon.
- Next.js (in `web/`): `npm run dev`, then `npx tsc --noEmit`, `npm run lint`, `npm run build` before declaring done.
- Dev tenant: http://grandhotel.localhost:3000, admin `admin@grandhotel.et` / `Grand2026!`;
  seeded staff `frontdesk@grandhotel.et` / `Front2026!` (Front Desk), `housekeeping@grandhotel.et` / `House2026!` (Housekeeping)

## Conventions

### Odoo 19
- Module names `hotel_*`, version `19.0.x.y.z`, license LGPL-3, author "Synergy Tech Solution".
- Build on native models (`res.partner`, `product.product`, `account.move`, `res.company`); don't duplicate them.
- New API routes go in `hotel_api` under `/hotel/api/v1/...`, `type="http"`, `auth="bearer"`, `csrf=False`,
  `save_session=False`, returning `request.make_json_response`. Business logic lives in models, not controllers.
- Availability must be protected at the database level (PostgreSQL exclusion constraint), not only in Python.
- Write Odoo tests (`tests/` in each module) for availability, pricing and folio posting.
- Fields that read a model some hotel roles can't access (e.g. rate plans for Housekeeping) get `groups=`, and each
  computed count has its own compute method; a shared compute reads every relation whenever one count is read.
  API tests call endpoints as each role (Housekeeping, Front Desk), not only as Manager.
- Odoo 19 specifics: `--with-demo` replaces demo-by-default; `res.users.authenticate(credential, env)`;
  database management functions require `list_db`, so admin scripts set `config["list_db"] = True` for their own process.

### Next.js 16 (breaking changes vs. older versions)
- Read `web/node_modules/next/dist/docs/` before using an unfamiliar API.
- Middleware is now `src/proxy.ts`. `cookies()` and `headers()` are async.
- Cache Components are on: request-time reads (cookies, headers, Odoo calls) go inside a `<Suspense>` boundary.
  Don't use `Date.now()`/`new Date()` in render paths; it triggers "Blocking Route" errors.
- Never import `server-only` modules (`lib/odoo.ts`, `lib/session.ts`) into client components.
  The gateway key and Odoo token must never reach the browser.
- Mutations are Server Actions in `src/app/actions/`.

### Ethiopia
- Currency ETB, VAT 15%, timezone Africa/Addis_Ababa, UI in English and Amharic (Amharic later via next-intl).
- Payment methods: Cash, Telebirr, CBE Birr, Card, Bank transfer (one Odoo journal each).

## Current status

- Phase 0 (foundation): done. Gate passed: demo tenant logs in and reaches the dashboard.
- Phase 1 (MVP, in progress):
  - `hotel_base`: done. In the template; grandhotel seeded with 1 property, 3 floors, 3 room types,
    20 rooms, BAR + CORP rate plans. Staff may only write room state fields; trusted code uses `sudo()`.
  - Rooms API (`/properties`, `/rooms`, `/room-types`, `PATCH /rooms/<id>`) + Next.js app shell and `/rooms` live room
    map: done (61 Odoo tests; tsc, lint, build clean; smoke-tested against grandhotel).
  - `account` + `l10n_et` in the template: done. Country ET, ETB, chart `et`, VAT 15% default sale tax (tax-excluded)
    on room-night products, fiscal year ends 7 July; grandhotel re-provisioned and seeded (66 Odoo tests; staff roles smoke-tested on /rooms).
  - Next: OCA accounting reports (`account_financial_report`, `account_tax_balance`, `mis_builder`; decision 22)
    → `hotel_reservation` → `hotel_folio` (incl. 10% service charge) → `hotel_audit` → owner dashboard with real KPIs.
  - Open questions: see the bottom of `docs/decisions.md`.
