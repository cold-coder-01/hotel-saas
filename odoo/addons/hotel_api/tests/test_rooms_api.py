import json
from datetime import date, timedelta

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import config, mute_logger

API = "/hotel/api/v1"
THURSDAY = date(2027, 1, 7)
FRIDAY = date(2027, 1, 8)


@tagged("post_install", "-at_install")
class TestRoomsApi(HttpCase):
    """Calls the API the way Next.js does: gateway headers plus a Bearer API key."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.company = env.company
        cls.property = env["hotel.property"].create({"name": "API Hotel", "code": "AH", "weekend_nights": "fri_sat"})
        cls.floor_1, cls.floor_2 = env["hotel.floor"].create([
            {"name": "Floor 1", "sequence": 1, "property_id": cls.property.id},
            {"name": "Floor 2", "sequence": 2, "property_id": cls.property.id},
        ])
        cls.type_std, cls.type_dlx = env["hotel.room.type"].create([
            {"name": "Standard", "code": "STD", "property_id": cls.property.id, "base_rate": 3000},
            {"name": "Deluxe", "code": "DLX", "property_id": cls.property.id, "base_rate": 5000},
        ])
        cls.room_101, cls.room_102, cls.room_201, cls.room_202 = env["hotel.room"].create([
            {"name": "101", "sequence": 1, "property_id": cls.property.id, "floor_id": cls.floor_1.id,
             "room_type_id": cls.type_std.id, "housekeeping_state": "dirty"},
            {"name": "102", "sequence": 2, "property_id": cls.property.id, "floor_id": cls.floor_1.id,
             "room_type_id": cls.type_std.id, "housekeeping_state": "clean"},
            {"name": "201", "sequence": 1, "property_id": cls.property.id, "floor_id": cls.floor_2.id,
             "room_type_id": cls.type_dlx.id, "housekeeping_state": "inspected"},
            {"name": "202", "sequence": 2, "property_id": cls.property.id, "floor_id": cls.floor_2.id,
             "room_type_id": cls.type_dlx.id, "housekeeping_state": "clean",
             "is_out_of_order": True, "out_of_order_reason": "Leak"},
        ])
        cls.plan_bar = env["hotel.rate.plan"].create({
            "name": "Best Available Rate", "code": "BAR", "sequence": 1, "property_id": cls.property.id,
            "line_ids": [(0, 0, {"room_type_id": cls.type_std.id, "weekday_price": 3000, "weekend_price": 3300})],
        })
        cls.plan_corp = env["hotel.rate.plan"].create({
            "name": "Corporate", "code": "CORP", "sequence": 2, "property_id": cls.property.id,
            "date_from": date(2027, 1, 1), "date_to": date(2027, 1, 31),
            "line_ids": [(0, 0, {"room_type_id": cls.type_std.id, "weekday_price": 2500})],
        })

        cls.company_b = env["res.company"].create({"name": "Other Hotel PLC"})
        cls.property_b = env["hotel.property"].create({"name": "Other Hotel", "code": "OH", "company_id": cls.company_b.id})
        type_b = env["hotel.room.type"].create({"name": "Std", "code": "STD", "property_id": cls.property_b.id})
        cls.room_b = env["hotel.room"].create({"name": "B1", "property_id": cls.property_b.id, "room_type_id": type_b.id})

        cls.tokens = {}
        for login, group in [
            ("api_housekeeping", "hotel_base.group_hotel_housekeeping"),
            ("api_front_desk", "hotel_base.group_hotel_front_desk"),
            ("api_manager", "hotel_base.group_hotel_manager"),
            ("api_no_hotel", "base.group_user"),
        ]:
            user = new_test_user(env, login=login, groups=group, name=login.replace("_", " ").title(),
                                 company_id=cls.company.id, company_ids=[(6, 0, cls.company.ids)])
            cls.tokens[login] = env["res.users.apikeys"].with_user(user).sudo()._generate(
                None, "test", fields.Datetime.now() + timedelta(hours=1),
            )

    def _call(self, path, user=None, method="GET", body=None, params=None):
        headers = {
            "X-Odoo-Database": self.env.cr.dbname,
            "X-Hotel-Gateway-Key": str(config.get("hotel_gateway_key")),
        }
        if user:
            headers["Authorization"] = f"Bearer {self.tokens[user]}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body)
        return self.url_open(f"{API}{path}", data=data, headers=headers, params=params, method=method,
                             allow_redirects=False)

    def _ok(self, path, user="api_manager", **kwargs):
        response = self._call(path, user, **kwargs)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _error(self, path, status, code, user="api_manager", **kwargs):
        response = self._call(path, user, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.json()["error"]["code"], code)
        return response.json()["error"]

    # --- auth -----------------------------------------------------------------

    @mute_logger("odoo.http")
    def test_requires_token(self):
        self.assertEqual(self._call("/rooms").status_code, 401)
        self.tokens["bogus"] = "not-a-real-key"
        self.assertEqual(self._call("/rooms", user="bogus").status_code, 401)

    def test_me_includes_roles(self):
        self.assertEqual(self._ok("/me")["user"]["roles"], ["manager", "front_desk", "housekeeping"])
        self.assertEqual(self._ok("/me", user="api_housekeeping")["user"]["roles"], ["housekeeping"])

    # --- properties -------------------------------------------------------------

    def test_properties_respect_company(self):
        properties = self._ok("/properties")["properties"]
        codes = {p["code"] for p in properties}
        self.assertIn("AH", codes)
        self.assertNotIn("OH", codes)
        prop = next(p for p in properties if p["code"] == "AH")
        self.assertEqual(prop["room_count"], 4)
        self.assertEqual(prop["tz"], "Africa/Addis_Ababa")

    def test_staff_roles_load_properties_and_rooms(self):
        # The /rooms screen calls both; Housekeeping has no rate-plan access and must still get 200.
        for user in ("api_housekeeping", "api_front_desk"):
            with self.subTest(user=user):
                prop = next(p for p in self._ok("/properties", user=user)["properties"] if p["code"] == "AH")
                self.assertEqual(prop["room_count"], 4)
                body = self._ok("/rooms", user=user, params={"property_id": self.property.id})
                self.assertEqual(len(body["rooms"]), 4)
                self.assertEqual(body["counts"]["total"], 4)

    # --- rooms ------------------------------------------------------------------

    def test_rooms_ordered_by_floor_with_names(self):
        data = self._ok("/rooms", params={"property_id": self.property.id})
        self.assertEqual([r["number"] for r in data["rooms"]], ["101", "102", "201", "202"])
        room = data["rooms"][3]
        self.assertEqual(room["status"], "out_of_order")
        self.assertEqual(room["housekeeping_state"], "clean")
        self.assertEqual(room["out_of_order_reason"], "Leak")
        self.assertEqual(room["floor"], {"id": self.floor_2.id, "name": "Floor 2", "level": 2})
        self.assertEqual(room["room_type"]["code"], "DLX")
        self.assertTrue(room["last_changed_by"])
        self.assertTrue(room["last_changed_at"].endswith("+03:00"))

    def test_rooms_filters(self):
        def numbers(**params):
            return [r["number"] for r in self._ok("/rooms", params={"property_id": self.property.id, **params})["rooms"]]

        self.assertEqual(numbers(floor_id=self.floor_2.id), ["201", "202"])
        self.assertEqual(numbers(room_type_id=self.type_std.id), ["101", "102"])
        self.assertEqual(numbers(housekeeping_state="dirty,inspected"), ["101", "201"])
        self.assertEqual(numbers(out_of_order="true"), ["202"])
        self.assertEqual(numbers(housekeeping_state="clean", out_of_order="false"), ["102"])

    def test_room_counts_ignore_state_filters(self):
        expected = {"total": 4, "inspected": 1, "clean": 1, "dirty": 1, "out_of_order": 1}
        data = self._ok("/rooms", params={"property_id": self.property.id, "housekeeping_state": "dirty"})
        self.assertEqual(len(data["rooms"]), 1)
        self.assertEqual(data["counts"], expected)
        floor = self._ok("/rooms", params={"floor_id": self.floor_1.id})["counts"]
        self.assertEqual(floor, {"total": 2, "inspected": 0, "clean": 1, "dirty": 1, "out_of_order": 0})

    def test_rooms_hide_other_company(self):
        numbers = [r["number"] for r in self._ok("/rooms")["rooms"]]
        self.assertNotIn("B1", numbers)

    def test_rooms_bad_parameters(self):
        self._error("/rooms", 400, "bad_request", params={"property_id": "abc"})
        self._error("/rooms", 400, "bad_request", params={"housekeeping_state": "bogus"})
        self._error("/rooms", 400, "bad_request", params={"out_of_order": "maybe"})

    def test_rooms_need_hotel_group(self):
        self._error("/rooms", 403, "forbidden", user="api_no_hotel")

    # --- room types -------------------------------------------------------------

    def test_room_types_weekday_and_weekend_rates(self):
        data = self._ok("/room-types", params={"property_id": self.property.id, "date": THURSDAY.isoformat()})
        self.assertEqual(data["rate_plan"]["code"], "BAR")  # default: first valid plan by sequence
        self.assertFalse(data["is_weekend"])
        rates = {rt["code"]: rt["rate"] for rt in data["room_types"]}
        self.assertEqual(rates, {"STD": 3000, "DLX": None})  # DLX has no BAR line

        friday = self._ok("/room-types", params={"property_id": self.property.id, "date": FRIDAY.isoformat()})
        self.assertTrue(friday["is_weekend"])
        self.assertEqual({rt["code"]: rt["rate"] for rt in friday["room_types"]}["STD"], 3300)

    def test_room_types_with_chosen_plan(self):
        data = self._ok("/room-types", params={"rate_plan_id": self.plan_corp.id, "date": FRIDAY.isoformat()})
        self.assertEqual(data["rate_plan"]["code"], "CORP")
        self.assertEqual({rt["code"]: rt["rate"] for rt in data["room_types"]}["STD"], 2500)

    def test_room_types_plan_not_valid(self):
        self._error("/room-types", 422, "rate_plan_not_valid",
                    params={"rate_plan_id": self.plan_corp.id, "date": "2027-02-01"})

    def test_room_types_bad_parameters(self):
        self._error("/room-types", 400, "bad_request")
        self._error("/room-types", 400, "bad_request", params={"property_id": self.property.id, "date": "08/01/2027"})
        self._error("/room-types", 404, "not_found", params={"property_id": self.property_b.id})

    def test_room_types_housekeeping_gets_no_rates(self):
        data = self._ok("/room-types", user="api_housekeeping", params={"property_id": self.property.id})
        self.assertIsNone(data["rate_plan"])
        self.assertTrue(all(rt["rate"] is None for rt in data["room_types"]))
        self._error("/room-types", 403, "forbidden", user="api_housekeeping",
                    params={"rate_plan_id": self.plan_bar.id})

    # --- PATCH room ---------------------------------------------------------------

    def test_housekeeping_marks_room(self):
        data = self._ok(f"/rooms/{self.room_101.id}", user="api_housekeeping", method="PATCH",
                        body={"housekeeping_state": "clean"})
        self.assertEqual(data["room"]["status"], "clean")
        self.assertEqual(data["room"]["last_changed_by"], "Api Housekeeping")
        self.room_101.invalidate_recordset()
        self.assertEqual(self.room_101.housekeeping_state, "clean")

    def test_front_desk_out_of_order_and_back(self):
        path = f"/rooms/{self.room_102.id}"
        data = self._ok(path, user="api_front_desk", method="PATCH",
                        body={"is_out_of_order": True, "out_of_order_reason": "  No hot water  "})
        self.assertEqual(data["room"]["status"], "out_of_order")
        self.assertEqual(data["room"]["out_of_order_reason"], "No hot water")
        data = self._ok(path, user="api_front_desk", method="PATCH", body={"is_out_of_order": False})
        self.assertEqual(data["room"]["status"], "clean")
        self.assertIsNone(data["room"]["out_of_order_reason"])

    def test_out_of_order_requires_reason(self):
        self._error(f"/rooms/{self.room_101.id}", 422, "validation_error", user="api_front_desk",
                    method="PATCH", body={"is_out_of_order": True})
        self.room_101.invalidate_recordset()
        self.assertFalse(self.room_101.is_out_of_order)  # rolled back

    def test_patch_rejects_other_fields_and_bad_values(self):
        path = f"/rooms/{self.room_101.id}"
        self._error(path, 400, "bad_request", method="PATCH", body={"name": "999"})
        self._error(path, 400, "bad_request", method="PATCH", body={"housekeeping_state": "sparkling"})
        self._error(path, 400, "bad_request", method="PATCH", body={"is_out_of_order": "yes"})
        self._error(path, 400, "bad_request", method="PATCH", body={})

    def test_patch_not_found(self):
        self._error(f"/rooms/{self.room_b.id}", 404, "not_found", method="PATCH", body={"housekeeping_state": "clean"})
        self._error("/rooms/999999", 404, "not_found", method="PATCH", body={"housekeeping_state": "clean"})

    def test_patch_needs_hotel_group(self):
        self._error(f"/rooms/{self.room_101.id}", 403, "forbidden", user="api_no_hotel", method="PATCH",
                    body={"housekeeping_state": "clean"})
