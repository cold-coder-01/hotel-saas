#!/usr/bin/env python3
"""Race real transactions against the double-booking protection (hotel_reservation).

Odoo's unit tests share one database cursor, so they can't run two transactions at once. This
script does: it opens one connection per thread, lets them book at the same moment and commits,
the way two front-desk agents (two HTTP requests) would. Each attempt is retried on serialization
errors exactly like Odoo retries an HTTP request.

    race 1  two bookings assign the SAME room for overlapping nights      -> exactly 1 succeeds
    race 2  two bookings take the LAST room of a type (no room assigned)  -> exactly 1 succeeds
    race 3  six bookings for a type with two rooms                        -> exactly 2 succeed
    race 4  a booking and an out-of-order block for the same room          -> exactly 1 succeeds
    race 5  two night postings for the same in-house stay (hotel_folio)    -> each night posted once

Afterwards it checks in SQL that no room is taken twice and no type is oversold, then deletes
everything it created. It writes and commits, so run it on a throwaway database built like the
template (hbtest), never on a hotel's database:

    docker compose -f infra/docker-compose.dev.yml exec odoo python3 /mnt/scripts/check_double_booking.py hbtest
"""

import argparse
import logging
import sys
import threading
import time
from datetime import timedelta

from odoo import api
from odoo.modules.registry import Registry
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY
from odoo.tools import config

PROTECTED = {"postgres", "template0", "template1", "hotel_template", "saas_control"}
CODE = "DBLCHK"
MAX_TRIES = 5  # as odoo.service.model.MAX_TRIES_ON_CONCURRENCY_FAILURE


def setup(env):
    prop = env["hotel.property"].create({"name": "Double-booking check", "code": CODE})
    single, double = env["hotel.room.type"].create([
        {"name": "Single (1 room)", "code": "ONE", "property_id": prop.id, "base_rate": 1000},
        {"name": "Twin (2 rooms)", "code": "TWO", "property_id": prop.id, "base_rate": 1000},
    ])
    rooms = env["hotel.room"].create([
        {"name": "D1", "property_id": prop.id, "room_type_id": single.id},
        {"name": "D2", "property_id": prop.id, "room_type_id": double.id},
        {"name": "D3", "property_id": prop.id, "room_type_id": double.id},
    ])
    plan = env["hotel.rate.plan"].create({
        "name": "Check", "code": CODE, "property_id": prop.id,
        "line_ids": [(0, 0, {"room_type_id": single.id}), (0, 0, {"room_type_id": double.id})],
    })
    guest = env["res.partner"].create({"name": "Double-booking check guest"})
    return prop, single, double, rooms, plan, guest


def run_race(db, label, attempts, expected):
    """`attempts`: functions taking an env; each runs in its own thread and transaction."""
    barrier = threading.Barrier(len(attempts))
    results = [None] * len(attempts)

    def worker(index, attempt):
        registry = Registry(db)
        for tries in range(1, MAX_TRIES + 1):
            with registry.cursor() as cr:
                env = api.Environment(cr, api.SUPERUSER_ID, {})
                try:
                    if tries == 1:
                        barrier.wait(timeout=30)
                    attempt(env)
                    if tries == 1 and index == 0:
                        time.sleep(0.5)  # keep the first transaction open while the others run into it
                    cr.commit()
                    results[index] = ("ok", tries)
                    return
                except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY:
                    cr.rollback()
                    continue
                except Exception as error:  # noqa: BLE001 - the refused bookings are the point
                    cr.rollback()
                    results[index] = (type(error).__name__, tries)
                    return
        results[index] = ("gave up after retries", MAX_TRIES)

    threads = [threading.Thread(target=worker, args=(i, a)) for i, a in enumerate(attempts)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    successes = sum(1 for status, _tries in results if status == "ok")
    refused = sorted({status for status, _tries in results if status != "ok"})
    retried = sum(1 for _status, tries in results if tries > 1)
    ok = successes == expected and all(s in ("ok", "RoomUnavailableError", "NoAvailabilityError") for s, _t in results)
    print(f"{'PASS' if ok else 'FAIL'}  {label}: {successes} of {len(attempts)} succeeded (expected {expected}); "
          f"refused with {refused or '-'}; {retried} retried after a serialization error")
    return ok


def booking(ids, room_type_id, room_id, start, nights):
    def attempt(env):
        reservation = env["hotel.reservation"].create({
            "property_id": ids["property"], "partner_id": ids["guest"], "rate_plan_id": ids["plan"],
            "arrival_date": start, "departure_date": start + timedelta(days=nights), "external_ref": CODE,
            "line_ids": [(0, 0, {"room_type_id": room_type_id, **({"room_id": room_id} if room_id else {})})],
        })
        reservation.action_confirm()
    return attempt


def block(room_id, start, nights):
    def attempt(env):
        env["hotel.room.block"].create({
            "room_id": room_id, "reason": CODE, "date_from": start, "date_to": start + timedelta(days=nights),
        })
    return attempt


def post_nights(reservation_id):
    def attempt(env):
        env["hotel.reservation"].browse(reservation_id)._post_room_nights()
    return attempt


def in_house_stay(env, ids, room, nights_before_today):
    """A stay checked in `nights_before_today` nights ago (its past nights not posted yet)."""
    today = env["hotel.property"].browse(ids["property"])._business_date()
    guest = env["res.partner"].browse(ids["guest"])
    guest.write({"hotel_nationality_id": env.ref("base.et").id, "hotel_id_type": "passport", "hotel_id_number": "DBLCHK-1"})
    room.housekeeping_state = "clean"
    reservation = env["hotel.reservation"].create({
        "property_id": ids["property"], "partner_id": ids["guest"], "rate_plan_id": ids["plan"],
        "arrival_date": today - timedelta(days=nights_before_today), "departure_date": today + timedelta(days=1),
        "external_ref": CODE, "line_ids": [(0, 0, {"room_type_id": room.room_type_id.id, "room_id": room.id})],
    })
    reservation.action_confirm()
    reservation.action_check_in()
    return reservation


def verify_postings(env, reservation_id, expected):
    env.cr.execute("""
        SELECT count(*), count(DISTINCT reservation_night_id) FROM hotel_folio_line WHERE reservation_id = %s
    """, [reservation_id])
    lines, nights = env.cr.fetchone()
    ok = lines == nights == expected
    print(f"{'PASS' if ok else 'FAIL'}  postings: {lines} room charges for {nights} nights (expected {expected}, each once)")
    return ok


def verify(env, prop_id):
    """No room twice on a night; no type sold beyond its rooms."""
    env.cr.execute("""
        SELECT a.id, b.id FROM hotel_room_occupancy a JOIN hotel_room_occupancy b
          ON a.room_id = b.room_id AND a.id < b.id AND a.holds_inventory AND b.holds_inventory
         AND daterange(a.date_from, a.date_to) && daterange(b.date_from, b.date_to)
         WHERE a.property_id = %s
    """, [prop_id])
    overlaps = env.cr.fetchall()
    prop = env["hotel.property"].browse(prop_id)
    today = prop._business_date()
    oversold = [
        (room_type, night["date"]) for room_type, nights in prop._availability(today, today + timedelta(days=60)).items()
        for night in nights if night["available"] < 0
    ]
    ok = not overlaps and not oversold
    print(f"{'PASS' if ok else 'FAIL'}  database: {len(overlaps)} rooms taken twice, {len(oversold)} oversold type-nights")
    return ok


def cleanup(env, prop_id):
    # Folios and their charges are never deleted through the ORM (hotel_folio); this is test data.
    env.cr.execute("DELETE FROM hotel_folio_line WHERE property_id = %s", [prop_id])
    env.cr.execute("UPDATE hotel_reservation SET room_folio_id = NULL WHERE property_id = %s", [prop_id])
    env.cr.execute("DELETE FROM hotel_folio WHERE property_id = %s", [prop_id])
    env.cr.execute("UPDATE hotel_reservation SET state = 'cancelled' WHERE property_id = %s AND state IN ('checked_in', 'checked_out')", [prop_id])
    env.invalidate_all()
    reservations = env["hotel.reservation"].search([("property_id", "=", prop_id)])
    for reservation in reservations.filtered(lambda r: r.state == "confirmed"):
        reservation.action_cancel()
    reservations.unlink()
    env["hotel.room.block"].search([("property_id", "=", prop_id)]).unlink()
    prop = env["hotel.property"].browse(prop_id)
    env["hotel.rate.plan"].search([("property_id", "=", prop_id)]).unlink()
    prop.room_ids.unlink()
    prop.room_type_ids.unlink()
    env["res.partner"].search([("name", "=", "Double-booking check guest")]).unlink()
    prop.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("database")
    parser.add_argument("--config", default="/etc/odoo/odoo.conf")
    args = parser.parse_args()
    if args.database in PROTECTED:
        sys.exit(f"ERROR: refusing to run on '{args.database}'")
    config.parse_config(["-c", args.config], setup_logging=False)
    logging.getLogger("odoo.sql_db").setLevel(logging.CRITICAL)  # refused attempts log "bad query"; expected here
    registry = Registry(args.database)
    with registry.cursor() as cr:
        env = api.Environment(cr, api.SUPERUSER_ID, {})
        if env["hotel.property"].search_count([("code", "=", CODE)]):
            sys.exit(f"ERROR: leftovers of an earlier run (property {CODE}) exist; delete them first")
        if env["hotel.reservation"].search_count([]):
            sys.exit("ERROR: this database has reservations; run the check on a throwaway database (hbtest)")
        prop, single, double, rooms, plan, guest = setup(env)
        cr.commit()
        ids = {"property": prop.id, "plan": plan.id, "guest": guest.id}
        start = prop._business_date() + timedelta(days=30)
        d1, d2, d3 = rooms.ids
        single_id, double_id = single.id, double.id
        stay = in_house_stay(env, ids, rooms[1], 2) if "hotel.folio" in env else None
        cr.commit()

    results = [
        run_race(args.database, "same room, overlapping nights",
                 [booking(ids, single_id, d1, start, 3), booking(ids, single_id, d1, start + timedelta(days=1), 3)], 1),
        run_race(args.database, "last room of a type, no room assigned",
                 [booking(ids, single_id, None, start + timedelta(days=10), 2)] * 2, 1),
        run_race(args.database, "six bookings for two rooms",
                 [booking(ids, double_id, None, start + timedelta(days=20), 2)] * 6, 2),
        run_race(args.database, "booking and out-of-order block, same room",
                 [booking(ids, double_id, d3, start + timedelta(days=25), 2), block(d3, start + timedelta(days=26), 2)], 1),
    ]
    if stay:
        results.append(run_race(args.database, "two night postings, same stay", [post_nights(stay.id)] * 2, 2))
    with registry.cursor() as cr:
        env = api.Environment(cr, api.SUPERUSER_ID, {})
        results.append(verify(env, ids["property"]))
        if stay:
            results.append(verify_postings(env, stay.id, 2))
        cleanup(env, ids["property"])
        cr.commit()
    if all(results):
        print("check_double_booking: no double booking under concurrent transactions")
    else:
        sys.exit("check_double_booking: FAILED")


if __name__ == "__main__":
    main()
