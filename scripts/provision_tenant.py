#!/usr/bin/env python3
"""Create a new hotel tenant by cloning the template database.

Runs inside the Odoo container (the scripts folder is mounted at /mnt/scripts):

    docker compose -f infra/docker-compose.dev.yml exec odoo \
        python3 /mnt/scripts/provision_tenant.py grandhotel \
        --company "Grand Hotel" --admin-login admin@grandhotel.et --admin-password 'S3cret!'

The tenant name becomes both the database name and the subdomain
(grandhotel -> grandhotel.app.et, or grandhotel.localhost:3000 in development).
"""

import argparse
import re
import sys

import odoo
from odoo import api
from odoo.modules.registry import Registry
from odoo.service import db as db_service
from odoo.tools import config

TENANT_RE = re.compile(r"^[a-z][a-z0-9]{2,29}$")
RESERVED = {
    "postgres", "template0", "template1", "hotel_template", "saas_control",
    "www", "app", "api", "admin", "odoo", "mail", "static", "status",
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tenant", help="3-30 lowercase letters/digits, starting with a letter")
    parser.add_argument("--company", required=True, help="Hotel or company name")
    parser.add_argument("--admin-login", required=True, help="Login (usually email) of the hotel's admin user")
    parser.add_argument("--admin-password", required=True)
    parser.add_argument("--admin-name", default="Administrator")
    parser.add_argument("--template", default="hotel_template")
    parser.add_argument("--config", default="/etc/odoo/odoo.conf")
    return parser.parse_args()


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def main():
    args = parse_args()
    tenant = args.tenant
    if not TENANT_RE.match(tenant) or tenant in RESERVED:
        fail(f"'{tenant}' is not a valid tenant name (3-30 lowercase letters/digits, starting with a letter)")
    if len(args.admin_password) < 8:
        fail("admin password must be at least 8 characters")

    config.parse_config(["-c", args.config], setup_logging=True)
    # The server runs with list_db = False (no public database manager). This script is
    # a trusted admin tool, so it re-enables database management for its own process only.
    config["list_db"] = True

    if not db_service.exp_db_exist(args.template):
        fail(f"template database '{args.template}' does not exist; run scripts/create_template.sh first")
    if db_service.exp_db_exist(tenant):
        fail(f"database '{tenant}' already exists")

    # Copies the database and filestore and gives the copy its own uuid and secret.
    db_service.exp_duplicate_database(args.template, tenant)

    with Registry(tenant).cursor() as cr:
        env = api.Environment(cr, api.SUPERUSER_ID, {})
        etb = env.ref("base.ETB")
        etb.active = True
        env.company.write({"name": args.company, "currency_id": etb.id})
        admin = env.ref("base.user_admin")
        admin.write({
            "name": args.admin_name,
            "login": args.admin_login,
            "email": args.admin_login if "@" in args.admin_login else False,
            "password": args.admin_password,
            "tz": "Africa/Addis_Ababa",
        })

    print(f"Tenant '{tenant}' is ready. Admin login: {args.admin_login}")


if __name__ == "__main__":
    main()
