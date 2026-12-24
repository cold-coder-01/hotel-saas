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
from odoo.fields import Command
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

    try:
        with Registry(tenant).cursor() as cr:
            env = api.Environment(cr, api.SUPERUSER_ID, {})
            configure_tenant(
                env,
                company=args.company,
                admin_login=args.admin_login,
                admin_password=args.admin_password,
                admin_name=args.admin_name,
            )
    except RuntimeError as error:
        # Don't leave a half-configured tenant behind.
        Registry.delete(tenant)
        db_service.exp_drop(tenant)
        fail(f"{error} (database '{tenant}' was removed)")

    print(f"Tenant '{tenant}' is ready. Admin login: {args.admin_login}")


def configure_tenant(env, company, admin_login, admin_password, admin_name="Administrator"):
    """Give a freshly cloned tenant its company and admin user.

    Kept separate from main() so hotel_base's tests can run the real provisioning logic.
    """
    # Country, currency, chart of accounts and fiscal year come from the template
    # (scripts/configure_template.py); the currency can't safely be changed here any more.
    if env.company.currency_id != env.ref("base.ETB"):
        raise RuntimeError(
            f"template company currency is {env.company.currency_id.name}, expected ETB; "
            "rebuild the template with scripts/create_template.sh --rebuild"
        )
    env.company.write({"name": company})
    admin = env.ref("base.user_admin")
    admin.write({
        "name": admin_name,
        "login": admin_login,
        "email": admin_login if "@" in admin_login else False,
        "password": admin_password,
        "tz": "Africa/Addis_Ababa",
    })
    # The tenant admin owns the hotel. hotel_base grants this in the template; make sure
    # it survives provisioning even if the template was built differently.
    owner = env.ref("hotel_base.group_hotel_owner", raise_if_not_found=False)
    if owner and admin not in owner.user_ids:
        owner.write({"user_ids": [Command.link(admin.id)]})
    return admin


if __name__ == "__main__":
    main()
