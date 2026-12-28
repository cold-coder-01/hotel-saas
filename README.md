# Hotel SaaS

Multi-tenant hotel management system: **Odoo 19 Community** (engine, accounting) + **Next.js 16** (daily operations UI).
Every hotel gets its own PostgreSQL database, cloned from `hotel_template`; the subdomain picks the database.

```
odoo/      Odoo image, config and our addons (hotel_tenant, hotel_api, hotel_base, hotel_reservation, hotel_folio, hotel_account_reports)
odoo/oca/  OCA repositories as git submodules (unmodified, pinned in odoo/oca/pins.txt)
web/       Next.js app (tenant from subdomain, login, rooms, front desk, tape chart, reservations, dashboard)
infra/     docker compose files
scripts/   create_template.sh, configure_template.py, provision_tenant.py, seed_demo_hotel.py, check_oca.sh, check_double_booking.py
docs/      decisions and API notes
```

## Quick start (development)

Requirements: Docker (or Podman with `podman compose`), Node.js 22.

0. Clone with the OCA submodules (or, in an existing clone, `git submodule update --init`):

   ```bash
   git clone --recurse-submodules <repo-url>
   ```

1. Start Postgres, Odoo and Redis:

   ```bash
   docker compose -f infra/docker-compose.dev.yml up -d --build
   ```

2. Build the template database (once, and again with `--rebuild` after module changes):

   ```bash
   docker compose -f infra/docker-compose.dev.yml exec odoo bash /mnt/scripts/create_template.sh
   ```

3. Create a demo hotel:

   ```bash
   docker compose -f infra/docker-compose.dev.yml exec odoo python3 /mnt/scripts/provision_tenant.py grandhotel --company "Grand Hotel Addis" --admin-login admin@grandhotel.et --admin-password 'Grand2026!'
   ```

4. Run the Next.js app:

   ```bash
   cd web && cp .env.example .env.local && npm install && npm run dev
   ```

5. Open <http://grandhotel.localhost:3000> and sign in with the admin login above.
   Accountants use the Odoo back office at <http://grandhotel.localhost:8070>.

`*.localhost` subdomains resolve to your machine in Chrome, Edge and Firefox without editing the hosts file.

## How a request finds its hotel

- Browser → `grandhotel.localhost:3000` → `web/src/proxy.ts` reads the subdomain and sets the tenant.
- Next.js server → Odoo `hotel_api` with `X-Odoo-Database: grandhotel` and `X-Hotel-Gateway-Key`.
- `hotel_tenant` (server-wide module) accepts that database only when the gateway key matches `hotel_gateway_key` in `odoo.conf`.
- Login returns a 12-hour Odoo API key, kept in an encrypted, HTTP-only cookie; later calls send it as `Authorization: Bearer`.
- Browsers opening Odoo directly are filtered by `dbfilter = ^%d$` (subdomain = database).

## API (v1)

| Method | Path | Auth | Returns |
| --- | --- | --- | --- |
| GET | `/hotel/api/v1/health` | none | tenant, Odoo version, hotel name |
| POST | `/hotel/api/v1/auth/login` | none | `token`, `expires_at`, `user` |
| GET | `/hotel/api/v1/me` | bearer | current user and company |
| POST | `/hotel/api/v1/auth/logout` | bearer | revokes the token |

Errors: `{"error": {"code": "...", "message": "..."}}` with a matching HTTP status.

## Security notes

- `hotel_gateway_key` (Odoo) and `ODOO_GATEWAY_KEY` (Next.js) must match and must never reach a browser.
  In production the public proxy strips `X-Odoo-Database` and `X-Hotel-Gateway-Key` from incoming requests.
- Change `admin_passwd`, `hotel_gateway_key` and `SESSION_SECRET` in every non-dev environment.
