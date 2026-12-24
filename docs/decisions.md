# Decisions

| # | Date | Decision | Why |
| --- | --- | --- | --- |
| 1 | 2026-12-10 | One PostgreSQL database per hotel, cloned from `hotel_template` | Odoo's native SaaS model; full isolation; per-tenant backup and restore |
| 2 | 2026-12-10 | Odoo 19 Community (LGPL) | Can be resold as a subscription |
| 3 | 2026-12-10 | Next.js for daily operations, Odoo back office for finance | Modern UI for staff and owners; accountants keep Odoo accounting |
| 4 | 2026-12-10 | API auth = Odoo 19 native API keys (`auth="bearer"`), 12-hour keys issued at login | No custom token store; keys revocable per login |
| 5 | 2026-12-10 | Tenant on API calls = `X-Odoo-Database` + gateway secret, checked by `hotel_tenant` | Odoo's dbfilter rejects the header on internal hosts; the secret stops browsers from choosing a database |
| 6 | 2026-12-10 | Tenant name = database name = subdomain: `^[a-z][a-z0-9]{2,29}$` | One identifier everywhere; safe as a DNS label and a database name |
| 7 | 2026-12-10 | Next.js 16 `proxy.ts` reads `X-Forwarded-Host` before `Host` | Next.js uses Host=localhost on internal renders; sessions stay tenant-bound, so this is safe |
| 8 | 2026-12-10 | `hotel_base` depends on `product` + `mail` only; `account` and `l10n_et` join the template in a separate step before `hotel_folio` | Keeps rooms independent of accounting; no real tenants yet, so the template is rebuilt instead of migrated |
| 9 | 2026-12-10 | Rate plan = header (code, VAT-inclusive flag, validity) + one price line per room type; room type `base_rate` is only the rack-rate default; weekend nights set per property (default Fri+Sat) | One "Corporate" plan instead of a copy per room type; reservations reference one plan; seasons can be added as dated lines later |
| 10 | 2026-12-10 | Hotel groups: Owner ⊃ Manager ⊃ (Front Desk + Housekeeping); staff may only write room state fields, enforced in `hotel.room.write()`, bypassed by `sudo` and managers | Field-level limits are not possible in `ir.model.access`; later modules change room state from trusted code |
| 11 | 2026-12-10 | Every hotel record carries a stored `company_id` from its property, filtered by global multi-company record rules; recommended one company per property | Each property keeps its own books; isolation inside a tenant with several properties |
| 12 | 2026-12-10 | Dev seed data comes from `scripts/seed_demo_hotel.py`, not module demo XML | The template is built without demo data, so demo XML never reaches a tenant |
| 13 | 2026-12-23 | `hotel_api` depends on each domain module it exposes (now `hotel_base`); API routes catch exceptions and roll back the transaction before returning JSON errors | One API module, one dependency chain; a JSON error response would otherwise commit half-done writes |
| 14 | 2026-12-23 | Room status for display = `out_of_order` if out of order, else the housekeeping state; `/rooms` counts ignore the state filters | One colour per room; filter chips keep their totals while one is selected |
| 15 | 2026-12-23 | `/rooms` filters live in the URL; the room map refreshes every 30 s while visible (`router.refresh()`), with optimistic updates from the Server Action | Shareable and back-button friendly; polling is enough until push updates (Odoo bus / SSE) are worth the complexity |
| 16 | 2026-12-23 | `/me` and login return hotel `roles`; Next.js keeps them in the session cookie for navigation and the post-login landing page | No extra Odoo call per page; Odoo still checks rights on every API call, and role changes apply at the next login |
| 17 | 2026-12-24 | The template gets `account` + `l10n_et` in a two-pass build: `base`, then country Ethiopia + ETB (`scripts/configure_template.py prepare`), then the modules, then `finalize` (chart `et`, fiscal year end, build check that fails the build) | Odoo picks the chart from the company country, and the currency is hard to change once accounting exists; a failing check stops a wrong template before any tenant is cloned |
| 18 | 2026-12-24 | Fiscal year ends 7 July (Sene 30), set in the template | Ethiopia's fiscal year; tenants inherit it |
| 19 | 2026-12-24 | Tenants inherit country, currency, chart and fiscal year from the template; `provision_tenant.py` only renames the company and sets the admin, and refuses (and drops the clone) if the template isn't ETB | One place for accounting setup; no currency changes on a database that has a chart |
| 20 | 2026-12-24 | Room-night products get their sale tax from Odoo's product default (company sale tax = `l10n_et` VAT 15%, tax-excluded); `hotel_base` creates them with only the room type's company active and still doesn't depend on `account` | No tax code in `hotel_base`; in a multi-company tenant a product never gets another company's tax |
| 21 | 2026-12-24 | VAT-inclusive rate plans and the 10% service charge (VAT charged on top of it) are handled in `hotel_folio`, e.g. with a "VAT 15% (incl.)" copy of the `l10n_et` tax chosen from the rate plan's `vat_included` | The `l10n_et` taxes and company default stay as Odoo ships them; inclusion is a pricing decision made per plan |
| 22 | 2026-12-24 | Accounting reports come from OCA `account_financial_report` + `account_tax_balance` (OCA/account-financial-reporting) and `mis_builder` (OCA/mis-builder), 19.0 branches; the next step after `account` + `l10n_et`. AGPL-3: use unmodified, or publish our changes | Odoo 19 Community has invoicing and journal entries, but the financial reports (P&L, balance sheet, tax report) are Enterprise; accountants need them in the back office |

## Open questions

| # | Raised | Question | Notes |
| --- | --- | --- | --- |
| Q1 | 2026-12-23 | Should setting `inspected` be restricted to a housekeeping supervisor or Manager? | Today any hotel role may set it. Would need a supervisor group (or Manager only) and a check in `hotel.room.write()` |
