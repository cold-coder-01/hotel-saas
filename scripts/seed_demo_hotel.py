#!/usr/bin/env python3
"""Seed a tenant with a demo hotel: 1 property, 3 floors, 3 room types, 20 rooms, 2 rate plans,
one Front Desk and one Housekeeping user, an out-of-order block, six reservations around the
business date (arriving today, in house, due out today, future, draft) and, with hotel_folio, their folios
(a city-ledger company billed for the corporate stay's nights, a restaurant charge, deposits, posted nights).

Development only. Idempotent: records are found by their codes and numbers, so running
it twice changes nothing. Never run it on hotel_template (tenants would inherit the data).

    docker compose -f infra/docker-compose.dev.yml exec odoo \
        python3 /mnt/scripts/seed_demo_hotel.py grandhotel
"""

import argparse
import sys
from datetime import date, timedelta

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
# room number: (reason, nights from today); an out-of-order block, created once
OUT_OF_ORDER = {"205": ("AC unit under repair", 5)}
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


# Demo reservations around the business date (T), found again by their external reference.
# ref, guest, registered, arrival (T+n), nights, source, [(room type, room or None)], target status
GUESTS = {
    "Abebe Kebede": ("+251911100001", "fayda", "1234 5678 9012"),
    "Sara Tesfaye": ("+251911100002", None, None),          # registration still missing (shows at check-in)
    "Daniel Haile": ("+251911100003", "passport", "EP4455667"),
    "Meron Alemu": ("+251911100004", "kebele", "AA-10-2233"),
    "Yonas Bekele": ("+251911100005", None, None),
    "Liya Girma": ("+251911100006", None, None),
}
RESERVATIONS = [
    ("SEED-01", "Abebe Kebede", 0, 2, "phone", [("STD", "101")], "confirmed"),        # arriving today, room ready
    ("SEED-02", "Sara Tesfaye", 0, 3, "website", [("DLX", None)], "confirmed"),       # arriving today, no room yet
    ("SEED-03", "Daniel Haile", -2, 4, "corporate", [("DLX", "202")], "checked_in"),  # in house
    ("SEED-04", "Meron Alemu", -3, 3, "walk_in", [("STE", "301")], "checked_in"),     # due out today
    ("SEED-05", "Yonas Bekele", 5, 2, "ota", [("STE", None), ("STD", None)], "confirmed"),
    ("SEED-06", "Liya Girma", 7, 1, "phone", [("STD", None)], "draft"),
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

    seed_out_of_order(env, prop)
    seed_reservations(env, prop, room_types)
    if "hotel.folio" in env:
        seed_folios(env, prop)
    seed_staff_users(env, company)
    return prop


def seed_out_of_order(env, prop):
    today = prop._business_date()
    for number, (reason, nights) in OUT_OF_ORDER.items():
        room = env["hotel.room"].search([("property_id", "=", prop.id), ("name", "=", number)], limit=1)
        if room and not env["hotel.room.block"].search_count([("room_id", "=", room.id)]):
            env["hotel.room.block"].create({
                "room_id": room.id, "reason": reason, "date_from": today, "date_to": today + timedelta(days=nights),
            })


def seed_reservations(env, prop, room_types):
    today = prop._business_date()
    rooms = {r.name: r for r in env["hotel.room"].search([("property_id", "=", prop.id)])}
    plan = env["hotel.rate.plan"].search([("property_id", "=", prop.id), ("code", "=", "BAR")], limit=1)
    ethiopia = env.ref("base.et")
    for ref, guest_name, arrival, nights, source, lines, target in RESERVATIONS:
        if env["hotel.reservation"].search_count([("property_id", "=", prop.id), ("external_ref", "=", ref)]):
            continue
        phone, id_type, id_number = GUESTS[guest_name]
        guest = get_or_create(env["res.partner"], [("name", "=", guest_name), ("phone", "=", phone)], {
            "name": guest_name, "phone": phone, "hotel_nationality_id": ethiopia.id,
            "hotel_id_type": id_type or False, "hotel_id_number": id_number or False,
        })
        arrival_date = today + timedelta(days=arrival)
        # A stay due out today is checked in with one more night, then shortened (check-in needs a
        # night ahead); in-house rooms are made clean first (check-in needs a clean room).
        departure = arrival_date + timedelta(days=nights)
        due_out_today = target == "checked_in" and departure <= today
        reservation = env["hotel.reservation"].create({
            "property_id": prop.id, "partner_id": guest.id, "rate_plan_id": plan.id, "source": source,
            "external_ref": ref, "arrival_date": arrival_date,
            "departure_date": today + timedelta(days=1) if due_out_today else departure,
            "adults": 1 + len(lines) // 2,
            "line_ids": [
                Command.create({"room_type_id": room_types[code].id, **({"room_id": rooms[number].id} if number else {})})
                for code, number in lines
            ],
        })
        if target in ("confirmed", "checked_in"):
            reservation.action_confirm()
        if target == "checked_in":
            reservation.line_ids.room_id.write({"housekeeping_state": "clean"})
            reservation.action_check_in()
            if due_out_today:
                reservation.write({"departure_date": today})


# hotel_folio: the corporate stay bills its room nights to a city-ledger company, the guest pays extras;
# deposits on a confirmed and an in-house stay. Created once (found again by partner, product, memo).
CITY_LEDGER_COMPANY = "Abyssinia Travel PLC"
FOLIO_SEED = {
    "SEED-01": {"deposit": ("telebirr", 2000.0, "TB-SEED-01")},
    "SEED-03": {"bill_rooms_to_company": True, "charges": [("restaurant", 850.0, 1, "Dinner")],
                "deposit": ("cash", 500.0, None)},
}


def seed_folios(env, prop):
    company_partner = get_or_create(env["res.partner"], [("name", "=", CITY_LEDGER_COMPANY), ("is_company", "=", True)],
                                    {"name": CITY_LEDGER_COMPANY, "is_company": True, "phone": "+251115500000"})
    if not company_partner.hotel_city_ledger:
        company_partner.hotel_city_ledger = True
    services = {p.hotel_service_type: p for p in env["product.product"].search([("hotel_service_type", "!=", False)])}
    reservations = env["hotel.reservation"].search([("property_id", "=", prop.id), ("external_ref", "in", list(FOLIO_SEED))])
    for reservation in reservations:
        spec = FOLIO_SEED[reservation.external_ref]
        guest_folio = reservation.folio_ids.filtered(lambda f: f.partner_id == reservation.partner_id)[:1]
        if spec.get("bill_rooms_to_company"):
            company_folio = reservation.folio_ids.filtered(lambda f: f.partner_id == company_partner)[:1]
            if not company_folio:
                company_folio = env["hotel.folio"]._hotel_create(company_partner, reservation=reservation)
                reservation.action_route_room_charges(company_folio)
        for service, price, quantity, description in spec.get("charges", []):
            if not guest_folio.line_ids.filtered(lambda l, d=description: l.name == d):
                guest_folio.action_add_charge(services[service], price, quantity, description)
        if spec.get("deposit") and not guest_folio.sudo()._payments():
            guest_folio.action_register_payment(*spec["deposit"])
    # Last nights of in-house guests (the hourly job would do the same).
    env["hotel.reservation"].search([("property_id", "=", prop.id), ("state", "=", "checked_in")])._post_room_nights()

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
        installed = env["ir.module.module"].search_count([("name", "=", "hotel_reservation"), ("state", "=", "installed")])
        if not installed:
            sys.exit(f"ERROR: hotel_reservation is not installed in '{args.tenant}'")
        prop = seed(env)
        print(
            f"Seeded '{args.tenant}': {prop.name} with {prop.floor_count} floors, "
            f"{prop.room_type_count} room types, {prop.room_count} rooms, {prop.rate_plan_count} rate plans; "
            f"staff users: {', '.join(login for login, *_ in STAFF_USERS)}; "
            f"{env['hotel.reservation'].search_count([('property_id', '=', prop.id)])} reservations, "
            f"{env['hotel.room.block'].search_count([('property_id', '=', prop.id)])} out-of-order blocks"
        )


if __name__ == "__main__":
    main()
