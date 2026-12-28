import json
from datetime import date, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import config, mute_logger

from odoo.addons.hotel_reservation.models.hotel_property import HotelProperty

API = "/hotel/api/v1"
TODAY = date(2027, 1, 4)  # a Monday; Friday and Saturday nights are weekend nights


def day(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


class ReservationsApiCase(HttpCase):
    """A property with rooms and a BAR plan, a registered guest and an API key per role; helpers that call
    the API the way Next.js does. Shared by the reservation and folio API tests."""

    current_today = TODAY

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.startClassPatcher(patch.object(HotelProperty, "_business_date", lambda prop: cls.current_today))
        env = cls.env
        cls.property = env["hotel.property"].create({"name": "API Hotel", "code": "RH", "weekend_nights": "fri_sat"})
        cls.type_std, cls.type_dlx = env["hotel.room.type"].create([
            {"name": "Standard", "code": "STD", "property_id": cls.property.id, "base_rate": 3000, "max_adults": 2},
            {"name": "Deluxe", "code": "DLX", "property_id": cls.property.id, "base_rate": 5000, "max_adults": 2},
        ])
        cls.room_101, cls.room_102, cls.room_201 = env["hotel.room"].create([
            {"name": "101", "property_id": cls.property.id, "room_type_id": cls.type_std.id, "housekeeping_state": "clean"},
            {"name": "102", "property_id": cls.property.id, "room_type_id": cls.type_std.id, "housekeeping_state": "dirty"},
            {"name": "201", "property_id": cls.property.id, "room_type_id": cls.type_dlx.id, "housekeeping_state": "inspected"},
        ])
        cls.plan = env["hotel.rate.plan"].create({
            "name": "Best Available Rate", "code": "BAR", "property_id": cls.property.id,
            "line_ids": [(0, 0, {"room_type_id": cls.type_std.id, "weekday_price": 3000, "weekend_price": 3300}),
                         (0, 0, {"room_type_id": cls.type_dlx.id, "weekday_price": 5000})],
        })
        cls.guest = env["res.partner"].create({
            "name": "Hanna Girma", "phone": "+251911223344", "hotel_nationality_id": env.ref("base.et").id,
            "hotel_id_type": "passport", "hotel_id_number": "EP1234567",
        })
        cls.tokens = {}
        for login, group in [
            ("rapi_front_desk", "hotel_base.group_hotel_front_desk"),
            ("rapi_housekeeping", "hotel_base.group_hotel_housekeeping"),
            ("rapi_manager", "hotel_base.group_hotel_manager"),
        ]:
            user = new_test_user(env, login=login, groups=group, company_id=env.company.id,
                                 company_ids=[(6, 0, env.company.ids)])
            cls.tokens[login] = env["res.users.apikeys"].with_user(user).sudo()._generate(
                None, "test", fields.Datetime.now() + timedelta(hours=1),
            )

    def set_today(self, value):
        cls = type(self)
        previous = cls.current_today
        cls.current_today = value
        self.addCleanup(setattr, cls, "current_today", previous)

    def _call(self, path, user="rapi_front_desk", method="GET", body=None, params=None):
        headers = {
            "X-Odoo-Database": self.env.cr.dbname,
            "X-Hotel-Gateway-Key": str(config.get("hotel_gateway_key")),
            "Authorization": f"Bearer {self.tokens[user]}",
        }
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body)
        return self.url_open(f"{API}{path}", data=data, headers=headers, params=params, method=method,
                             allow_redirects=False)

    def _ok(self, path, status=200, **kwargs):
        response = self._call(path, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def _error(self, path, status, code, **kwargs):
        with mute_logger("odoo.sql_db", "odoo.http"):
            response = self._call(path, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.json()["error"]["code"], code, response.text)
        return response.json()["error"]

    def _book(self, arrival=0, nights=2, lines=None, confirm=True, **extra):
        body = {
            "property_id": self.property.id, "guest_id": self.guest.id,
            "arrival_date": day(arrival), "departure_date": day(arrival + nights),
            "lines": lines or [{"room_type_id": self.type_std.id}], "confirm": confirm, **extra,
        }
        return self._ok("/reservations", status=201, method="POST", body=body)["reservation"]

@tagged("post_install", "-at_install")
class TestReservationsApi(ReservationsApiCase):
    """Reservation routes called as each role, the way Next.js calls them."""

    # --- availability ------------------------------------------------------------------------

    def test_availability_counts_and_prices(self):
        self._book(0, 2, [{"room_type_id": self.type_std.id, "room_id": self.room_101.id}])
        data = self._ok("/availability", params={"property_id": self.property.id, "date_from": day(0), "date_to": day(6)})
        std = next(t for t in data["room_types"] if t["code"] == "STD")
        self.assertEqual([n["available"] for n in std["nights"]], [1, 1, 2, 2, 2, 2])
        self.assertEqual([n["price"] for n in std["nights"]], [3000, 3000, 3000, 3000, 3300, 3300])
        self.assertEqual((std["available"], std["total_price"]), (1, 18600))
        self.assertEqual((data["rate_plan"]["code"], data["business_date"]), ("BAR", day(0)))

    def test_availability_bad_parameters(self):
        params = {"property_id": self.property.id, "date_from": day(2), "date_to": day(1)}
        self._error("/availability", 400, "bad_request", params=params)
        self._error("/availability", 400, "bad_request", params={"date_from": day(0), "date_to": day(1)})
        self._error("/availability", 400, "bad_request",
                    params={"property_id": self.property.id, "date_from": day(0), "date_to": day(200)})

    # --- the whole stay as Front Desk -------------------------------------------------------------

    def test_book_check_in_and_check_out(self):
        # A phone booking for a new guest: no ID needed yet.
        reservation = self._ok("/reservations", status=201, method="POST", body={
            "property_id": self.property.id, "guest": {"name": "Dawit Alemu", "phone": "+251900000001"},
            "arrival_date": day(0), "departure_date": day(2), "adults": 2, "source": "phone",
            "lines": [{"room_type_id": self.type_std.id}], "confirm": True,
        })["reservation"]
        self.assertEqual((reservation["state"], reservation["amount_total"], reservation["amount_fixed"]), ("confirmed", 6000, True))
        self.assertEqual(reservation["guest"]["nationality"]["code"], "ET")
        self.assertEqual(reservation["guest"]["registration_missing"], ["ID type", "ID number"])
        self.assertIn("check_in", reservation["actions"])
        line_id = reservation["lines"][0]["id"]
        path = f"/reservations/{reservation['id']}"

        options = self._ok(f"{path}/room-options", params={"line_id": line_id})["rooms"]
        self.assertEqual({(r["number"], r["free"], r["housekeeping_state"]) for r in options},
                         {("101", True, "clean"), ("102", True, "dirty")})

        # Check-in needs the registration; the dirty room is refused.
        self._error(f"{path}/check-in", 422, "validation_error", method="POST",
                    body={"rooms": [{"line_id": line_id, "room_id": self.room_101.id}]})
        registration = {"id_type": "fayda", "id_number": "1111 2222 3333"}
        self._error(f"{path}/check-in", 422, "validation_error", method="POST",
                    body={"guest": registration, "rooms": [{"line_id": line_id, "room_id": self.room_102.id}]})
        reservation = self._ok(f"{path}/check-in", method="POST",
                               body={"guest": registration, "rooms": [{"line_id": line_id, "room_id": self.room_101.id}]})["reservation"]
        self.assertEqual((reservation["state"], reservation["lines"][0]["room"]["number"]), ("checked_in", "101"))
        self.assertEqual(reservation["guest"]["registration_missing"], [])

        # Housekeeping's room map shows the room occupied, without any guest data.
        rooms = self._ok("/rooms", user="rapi_housekeeping", params={"property_id": self.property.id})["rooms"]
        room = next(r for r in rooms if r["number"] == "101")
        self.assertEqual(room["occupancy"], "occupied")
        self.assertNotIn("Dawit", json.dumps(rooms))
        self.assertNotIn("1111 2222 3333", json.dumps(rooms))

        self.set_today(TODAY + timedelta(days=2))
        rooms = self._ok("/rooms", user="rapi_housekeeping", params={"property_id": self.property.id})["rooms"]
        self.assertEqual(next(r for r in rooms if r["number"] == "101")["occupancy"], "departing")
        departures = self._ok("/reservations", params={"property_id": self.property.id, "view": "departures"})
        self.assertEqual([r["id"] for r in departures["reservations"]], [reservation["id"]])
        # Check-out waits for the folio to be paid (409 with the amount), then invoices it.
        error = self._error(f"{path}/check-out", 409, "folio_unsettled", method="POST", body={})
        self.assertEqual(error["balance"], 6000.0)
        self._ok(f"/folios/{error['folio_id']}/payments", status=201, method="POST", body={"method": "cash", "amount": 6000})
        reservation = self._ok(f"{path}/check-out", method="POST", body={})["reservation"]
        self.assertEqual(reservation["state"], "checked_out")
        self.room_101.invalidate_recordset()
        self.assertEqual(self.room_101.housekeeping_state, "dirty")

    def test_conflicts_return_409(self):
        self._book(0, 2, [{"room_type_id": self.type_std.id, "room_id": self.room_101.id}])
        second = self._book(1, 2, [{"room_type_id": self.type_std.id, "room_id": self.room_101.id}], confirm=False)
        error = self._error(f"/reservations/{second['id']}/confirm", 409, "room_unavailable", method="POST", body={})
        self.assertIn("101", error["message"])
        self._book(0, 2, [{"room_type_id": self.type_dlx.id}])
        error = self._error("/reservations", 409, "no_availability", method="POST", body={
            "property_id": self.property.id, "guest_id": self.guest.id, "arrival_date": day(1), "departure_date": day(2),
            "lines": [{"room_type_id": self.type_dlx.id}], "confirm": True,
        })
        self.assertIn("Deluxe", error["message"])
        # Nothing of the refused booking was kept.
        self.assertEqual(self.env["hotel.reservation"].search_count([("arrival_date", "=", day(1)), ("line_ids.room_type_id", "=", self.type_dlx.id)]), 0)

    def test_date_change_keeps_confirmed_prices(self):
        reservation = self._book(1, 2)                                   # Tue + Wed at 3000
        self.plan.line_ids.filtered(lambda l: l.room_type_id == self.type_std).weekday_price = 3500
        data = self._ok(f"/reservations/{reservation['id']}", method="PATCH",
                        body={"arrival_date": day(0), "departure_date": day(4)})["reservation"]
        self.assertEqual([(n["date"], n["price"]) for n in data["nights_detail"]],
                         [(day(0), 3500), (day(1), 3000), (day(2), 3000), (day(3), 3500)])
        data = self._ok(f"/reservations/{reservation['id']}", method="PATCH", body={"departure_date": day(2)})["reservation"]
        self.assertEqual([(n["date"], n["price"]) for n in data["nights_detail"]], [(day(0), 3500), (day(1), 3000)])

    def test_patch_rooms_and_move(self):
        reservation = self._book(0, 3, [{"room_type_id": self.type_std.id}])
        path = f"/reservations/{reservation['id']}"
        data = self._ok(path, method="PATCH", body={
            "add_lines": [{"room_type_id": self.type_dlx.id}], "adults": 3,
            "assign_rooms": [{"line_id": reservation["lines"][0]["id"], "room_id": self.room_101.id}],
        })["reservation"]
        self.assertEqual((len(data["lines"]), data["adults"], data["rooms"]), (2, 3, ["101"]))
        std_line = data["lines"][0]["id"]
        self.room_102.housekeeping_state = "clean"
        data = self._ok(f"{path}/move-room", method="POST", body={"line_id": std_line, "room_id": self.room_102.id, "date": day(1)})["reservation"]
        self.assertEqual(sorted((l["room"]["number"] if l["room"] else None, l["date_from"]) for l in data["lines"] if l["room_type"]["code"] == "STD"),
                         [("101", day(0)), ("102", day(1))])

    def test_room_options_from_a_later_night(self):
        # Room 102 is taken on night 0 only; a move from night 1 may use it.
        self._book(0, 1, [{"room_type_id": self.type_std.id, "room_id": self.room_102.id}])
        reservation = self._book(0, 3, [{"room_type_id": self.type_std.id, "room_id": self.room_101.id}])
        path = f"/reservations/{reservation['id']}/room-options"
        line_id = reservation["lines"][0]["id"]

        def free(params):
            return {r["number"]: r["free"] for r in self._ok(path, params={"line_id": line_id, **params})["rooms"]}

        self.assertEqual(free({}), {"101": True, "102": False})
        self.assertEqual(free({"date": day(1)}), {"101": True, "102": True})
        self._error(path, 400, "bad_request", params={"line_id": line_id, "date": day(3)})

    def test_tape_chart(self):
        booked = self._book(0, 2, [{"room_type_id": self.type_std.id, "room_id": self.room_101.id}])
        self._book(1, 1, [{"room_type_id": self.type_dlx.id}])
        self._ok("/room-blocks", status=201, method="POST",
                 body={"room_id": self.room_102.id, "date_from": day(3), "date_to": day(5), "reason": "Paint"})
        data = self._ok("/tape-chart", params={"property_id": self.property.id, "date_from": day(0), "date_to": day(7)})
        self.assertEqual([r["number"] for r in data["rooms"]], ["101", "102", "201"])
        kinds = {(s["kind"], s["room_id"]) for s in data["segments"]}
        self.assertEqual(kinds, {("stay", self.room_101.id), ("block", self.room_102.id)})
        stay = next(s for s in data["segments"] if s["kind"] == "stay")
        self.assertEqual((stay["reservation"]["name"], stay["reservation"]["guest"]), (booked["name"], "Hanna Girma"))
        self.assertEqual(len(data["unassigned"]), 1)
        self.assertEqual({a["room_type"]["code"] for a in data["availability"]}, {"STD", "DLX"})

    def test_lists_and_guest_search(self):
        arriving = self._book(0, 2)
        self._book(3, 2)
        data = self._ok("/reservations", params={"property_id": self.property.id, "view": "arrivals"})
        self.assertEqual([r["id"] for r in data["reservations"]], [arriving["id"]])
        data = self._ok("/reservations", params={"q": "Hanna"})
        self.assertEqual(data["total"], 2)
        guests = self._ok("/guests", params={"q": "EP1234"})["guests"]
        self.assertEqual((guests[0]["name"], guests[0]["id_type"]), ("Hanna Girma", "passport"))

    def test_validation_errors(self):
        base = {"property_id": self.property.id, "guest_id": self.guest.id, "arrival_date": day(0), "departure_date": day(2)}
        self._error("/reservations", 400, "bad_request", method="POST", body=base)  # no lines
        self._error("/reservations", 400, "bad_request", method="POST", body={**base, "arrival_date": "04/01/2027",
                                                                             "lines": [{"room_type_id": self.type_std.id}]})
        self._error("/reservations", 400, "bad_request", method="POST", body={**base, "lines": [{"room_type_id": self.type_std.id}],
                                                                             "source": "carrier_pigeon"})
        self._error("/reservations", 422, "validation_error", method="POST", body={**base, "departure_date": day(0),
                                                                                  "lines": [{"room_type_id": self.type_std.id}]})
        reservation = self._book(0, 2)
        self._error(f"/reservations/{reservation['id']}", 400, "bad_request", method="PATCH", body={"state": "checked_in"})
        self._error(f"/reservations/{reservation['id']}/teleport", 404, "not_found", method="POST", body={})
        self._error("/reservations/999999", 404, "not_found")

    # --- roles -------------------------------------------------------------------------------

    def test_countries_and_rate_plans(self):
        data = self._ok("/countries")
        ethiopia = self.env.ref("base.et")
        self.assertEqual(data["default_id"], ethiopia.id)
        self.assertIn({"id": ethiopia.id, "code": "ET", "name": ethiopia.name}, data["countries"])
        self.env["hotel.rate.plan"].create({
            "name": "Corporate", "code": "CORP", "property_id": self.property.id, "sequence": 20,
            "date_from": TODAY + timedelta(days=10),
        })
        plans = self._ok("/rate-plans", params={"property_id": self.property.id})["rate_plans"]
        self.assertEqual([p["code"] for p in plans], ["BAR", "CORP"])
        plans = self._ok("/rate-plans", params={"property_id": self.property.id, "date": day(0)})["rate_plans"]
        self.assertEqual([p["code"] for p in plans], ["BAR"])
        self._error("/rate-plans", 400, "bad_request")

    def test_housekeeping_has_no_reservation_access(self):
        reservation = self._book(0, 2)
        for path, params in [
            ("/reservations", None), (f"/reservations/{reservation['id']}", None), ("/guests", {"q": "Hanna"}),
            ("/availability", {"property_id": self.property.id, "date_from": day(0), "date_to": day(1)}),
            ("/tape-chart", {"property_id": self.property.id, "date_from": day(0), "date_to": day(1)}),
            ("/countries", None), ("/rate-plans", {"property_id": self.property.id}),
        ]:
            with self.subTest(path=path):
                self._error(path, 403, "forbidden", user="rapi_housekeeping", params=params)
        self._error(f"/reservations/{reservation['id']}/check-in", 403, "forbidden", user="rapi_housekeeping",
                    method="POST", body={})

    def test_housekeeping_manages_out_of_order(self):
        block = self._ok("/room-blocks", status=201, user="rapi_housekeeping", method="POST",
                         body={"room_id": self.room_201.id, "date_from": day(0), "date_to": day(3), "reason": "AC repair"})["block"]
        rooms = self._ok("/rooms", user="rapi_housekeeping", params={"property_id": self.property.id})["rooms"]
        room = next(r for r in rooms if r["number"] == "201")
        self.assertEqual((room["status"], room["out_of_order_until"]), ("out_of_order", day(3)))
        data = self._ok(f"/room-blocks/{block['id']}", user="rapi_housekeeping", method="PATCH", body={"date_to": day(0)})
        self.assertIsNone(data["block"])
        # The PATCH /rooms way: until a given date.
        data = self._ok(f"/rooms/{self.room_201.id}", user="rapi_housekeeping", method="PATCH",
                        body={"is_out_of_order": True, "out_of_order_reason": "Leak", "out_of_order_until": day(4)})
        self.assertEqual((data["room"]["status"], data["room"]["out_of_order_until"]), ("out_of_order", day(4)))
        # A block over a booked room is refused.
        self._book(5, 2, [{"room_type_id": self.type_std.id, "room_id": self.room_101.id}])
        self._error("/room-blocks", 409, "room_unavailable", user="rapi_housekeeping", method="POST",
                    body={"room_id": self.room_101.id, "date_from": day(6), "date_to": day(8), "reason": "Paint"})
