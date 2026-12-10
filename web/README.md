# web

Next.js 16 front end for Hotel SaaS. See the root README for setup.

- `src/proxy.ts` picks the tenant from the subdomain
- `src/lib/odoo.ts` calls hotel_api (server-side only)
- `src/lib/session.ts` encrypted session cookie
- `src/app/actions/auth.ts` login and logout
