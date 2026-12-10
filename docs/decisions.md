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
