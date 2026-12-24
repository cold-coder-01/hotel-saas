#!/usr/bin/env python3
"""Seed a tenant with a demo hotel: 1 property, 3 floors, 3 room types, 20 rooms, 2 rate plans,
and one Front Desk and one Housekeeping user.

Development only. Idempotent: records are found by their codes and numbers, so running
it twice changes nothing. Never run it on hotel_template (tenants would inherit the data).

    docker compose -f infra/docker-compose.dev.yml exec odoo \
        python3 /mnt/scripts/seed_demo_hotel.py grandhotel
"""

import argparse
import sys
from datetime import date

from odoo import api
from odoo.fields import Command
from odoo.modules.registry import Registry
from odoo.tools import config

PROTECTED = {"postgres", "template0", "template1", "hotel_template", "saas_control"}

PROPERTY = {"code": "GH", "name": "Grand Hotel Addis", "weekend_nights": "fri_sat"}
FLOORS = [("Floor 1", 1), ("Floor 2", 2), ("Floor 3", 3)]
# code, name, adults, children, base rate (ETB), amenity xml ids
ROOM_TYPES = [
    ("STD", "Standard Queen", 2, 1, 3500, ["wifi", "tv", "kettle", "desk"]),
    ("DLX", "Deluxe King", 2, 1, 5500, ["wifi", "ac", "tv", "minibar", "safe", "kettle", "desk"]),
    ("STE", "Executive Suite", 2, 2, 9500, ["wifi", "ac", "tv", "minibar", "safe", "kettle", "desk", "bathtub", "balcony"]),
]
# floor level, room type code, room numbers
ROOMS = [
    (1, "STD", range(101, 109)),
    (2, "DLX", range(201, 209)),
    (3, "STE", range(301, 305)),
]
OUT_OF_ORDER = {"205": "AC unit under repair"}
STATES = ["clean", "dirty", "inspected"]
# code, name, vat_included, valid from, valid to, {room type: (weekday, weekend)}
RATE_PLANS = [
    ("BAR", "Best Available Rate", True, None, None,
     {"STD": (3500, 3850), "DLX": (5500, 6050), "STE": (9500, 10450)}),
    ("CORP", "Corporate", True, date(2027, 1, 1), date(2027, 12, 31),
     {"STD": (2975, 0), "DLX": (4675, 0), "STE": (8075, 0)}),
]
# One user per staff role, to test each role's view. Login is the email; dev passwords only.
# The password is set when the user is created; rerunning keeps the user and only re-adds the group.
STAFF_USERS = [
    ("frontdesk@grandhotel.et", "Front Desk", "Front2026!", "hotel_base.group_hotel_front_desk"),
    ("housekeeping@grandhotel.et", "Housekeeping", "House2026!", "hotel_base.group_hotel_housekeeping"),
]


def get_or_create(model, domain, vals):
    record = model.with_context(active_test=False).search(domain, limit=1)
    return record if record else model.create(vals)


def seed(env):
    company = env.ref("base.main_company")
    prop = get_or_create(
        env["hotel.property"],
        [("company_id", "=", company.id), ("code", "=", PROPERTY["code"])],
        {**PROPERTY, "company_id": company.id, "partner_id": company.partner_id.id},
    )

    floors = {}
    for name, level in FLOORS:
        floors[level] = get_or_create(
            env["hotel.floor"],
            [("property_id", "=", prop.id), ("name", "=", name)],
            {"name": name, "sequence": level, "property_id": prop.id},
        )

    room_types = {}
    for seq, (code, name, adults, children, rate, amenities) in enumerate(ROOM_TYPES, start=1):
        room_types[code] = get_or_create(
            env["hotel.room.type"],
            [("property_id", "=", prop.id), ("code", "=", code)],
            {
                "name": name, "code": code, "sequence": seq, "property_id": prop.id,
                "max_adults": adults, "max_children": children, "base_rate": rate,
                "amenity_ids": [Command.set([env.ref(f"hotel_base.amenity_{a}").id for a in amenities])],
            },
        )

    count = 0
    for level, type_code, numbers in ROOMS:
        for number in numbers:
            name = str(number)
            get_or_create(
                env["hotel.room"],
                [("property_id", "=", prop.id), ("name", "=", name)],
                {
                    "name": name, "sequence": number, "property_id": prop.id,
                    "floor_id": floors[level].id, "room_type_id": room_types[type_code].id,
                    "housekeeping_state": STATES[count % len(STATES)],
                    "is_out_of_order": name in OUT_OF_ORDER,
                    "out_of_order_reason": OUT_OF_ORDER.get(name, False),
                },
            )
            count += 1

    for seq, (code, name, vat_included, date_from, date_to, prices) in enumerate(RATE_PLANS, start=1):
        get_or_create(
            env["hotel.rate.plan"],
            [("property_id", "=", prop.id), ("code", "=", code)],
            {
                "name": name, "code": code, "sequence": seq, "property_id": prop.id,
                "vat_included": vat_included, "date_from": date_from, "date_to": date_to,
                "line_ids": [
                    Command.create({"room_type_id": room_types[t].id, "weekday_price": wd, "weekend_price": we})
                    for t, (wd, we) in prices.items()
                ],
            },
        )

    seed_staff_users(env, company)
    return prop


def seed_staff_users(env, company):
    users = env["res.users"].with_context(active_test=False, no_reset_password=True)
    for login, name, password, group_xmlid in STAFF_USERS:
        group = env.ref(group_xmlid)
        user = users.search([("login", "=", login)], limit=1)
        if not user:
            # The hotel groups imply base.group_user, so this is an internal user with only that role.
            user = users.create({
                "name": name, "login": login, "email": login, "password": password,
                "tz": "Africa/Addis_Ababa", "company_id": company.id, "company_ids": [Command.set([company.id])],
                "group_ids": [Command.set([group.id])],
            })
        elif group not in user.group_ids:
            user.write({"group_ids": [Command.link(group.id)]})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tenant")
    parser.add_argument("--config", default="/etc/odoo/odoo.conf")
    args = parser.parse_args()
    if args.tenant in PROTECTED:
        sys.exit(f"ERROR: refusing to seed '{args.tenant}'")

    config.parse_config(["-c", args.config], setup_logging=True)
    with Registry(args.tenant).cursor() as cr:
        env = api.Environment(cr, api.SUPERUSER_ID, {})
        installed = env["ir.module.module"].search_count([("name", "=", "hotel_base"), ("state", "=", "installed")])
        if not installed:
            sys.exit(f"ERROR: hotel_base is not installed in '{args.tenant}'")
        prop = seed(env)
        print(
            f"Seeded '{args.tenant}': {prop.name} with {prop.floor_count} floors, "
            f"{prop.room_type_count} room types, {prop.room_count} rooms, {prop.rate_plan_count} rate plans; "
            f"staff users: {', '.join(login for login, *_ in STAFF_USERS)}"
        )


if __name__ == "__main__":
    main()
