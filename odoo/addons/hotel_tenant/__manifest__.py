{
    "name": "Hotel SaaS - Tenant Gateway",
    "summary": "Lets the trusted Next.js gateway choose the tenant database per request",
    "version": "19.0.1.0.0",
    "category": "Hidden",
    "license": "LGPL-3",
    "author": "Synergy Tech Solution",
    "depends": ["base"],
    "post_load": "post_load",
    "installable": True,
    # Loaded as a server-wide module (server_wide_modules in odoo.conf); never installed in a database.
    "auto_install": False,
}
