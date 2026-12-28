import json
from datetime import timedelta

from odoo.tests import tagged

from .test_reservations_api import TODAY, ReservationsApiCase


@tagged("post_install", "-at_install")
class TestFoliosApi(ReservationsApiCase):
    """Folio routes as Front Desk, Manager and Housekeeping."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.partner"].create({"name": "Ethio Travel PLC", "is_company": True})

    def services(self, user="rapi_front_desk"):
        return {s["type"]: s for s in self._ok("/services", user=user)["services"]}

    def stay(self, nights=2):
        reservation = self._book(0, nights, [{"room_type_id": self.type_std.id, "room_id": self.room_101.id}])
        self._ok(f"/reservations/{reservation['id']}/check-in", method="POST", body={})
        return reservation

    def folios(self, reservation, user="rapi_front_desk"):
        return self._ok(f"/reservations/{reservation['id']}/folios", user=user)

    def test_deposit_extras_and_check_out(self):
        reservation = self._book(0, 2, [{"room_type_id": self.type_std.id, "room_id": self.room_101.id}])
        self.assertIn("take_payment", reservation["actions"])
        data = self.folios(reservation)
        self.assertEqual(len(data["folios"]), 1)
        folio = data["folios"][0]
        self.assertEqual((folio["kind"], folio["bill_to"]["name"], folio["total"]), ("stay", "Hanna Girma", 0.0))
        self.assertEqual([n["total"] for n in data["pending_nights"]], [3000.0, 3000.0])
        path = f"/folios/{folio['id']}"

        # A deposit at booking: the reference is required except for cash.
        self._error(f"{path}/payments", 422, "validation_error", method="POST", body={"method": "telebirr", "amount": 2000})
        self._error(f"{path}/payments", 400, "bad_request", method="POST", body={"method": "paypal", "amount": 2000})
        self._error(f"{path}/payments", 400, "bad_request", method="POST", body={"method": "cash", "amount": -5})
        folio = self._ok(f"{path}/payments", status=201, method="POST",
                         body={"method": "telebirr", "amount": 2000, "reference": "TB-778"})["folio"]
        self.assertEqual((folio["paid"], folio["balance"]), (2000.0, -2000.0))
        self.assertEqual(folio["payments"][0]["method"], "telebirr")
        self.assertEqual(folio["payments"][0]["reference"], "TB-778")

        self._ok(f"/reservations/{reservation['id']}/check-in", method="POST", body={})
        minibar = self.services()["minibar"]
        self.assertTrue(minibar["service_charge"])
        folio = self._ok(f"{path}/charges", status=201, method="POST",
                         body={"product_id": minibar["id"], "price_unit": 100, "quantity": 2})["folio"]
        self.assertEqual((folio["subtotal"], folio["service_charge"], folio["vat"], folio["total"]), (200.0, 20.0, 33.0, 253.0))

        self.set_today(TODAY + timedelta(days=2))
        data = self.folios(reservation)
        self.assertEqual(data["folios"][0]["balance_due"], 4253.0)
        error = self._error(f"/reservations/{reservation['id']}/check-out", 409, "folio_unsettled", method="POST", body={})
        self.assertEqual((error["folio_id"], error["balance"]), (folio["id"], 4253.0))
        self.assertIn("4,253.00", error["message"])
        self._ok(f"{path}/payments", status=201, method="POST", body={"method": "card", "amount": 4253, "reference": "POS-1"})
        self._ok(f"/reservations/{reservation['id']}/check-out", method="POST", body={})
        folio = self._ok(path)["folio"]
        self.assertEqual((folio["state"], folio["balance"], folio["total"]), ("invoiced", 0.0, 6253.0))
        self.assertTrue(folio["invoice"]["name"])
        self.assertEqual(sorted(line["kind"] for line in folio["lines"]), ["room", "room", "service"])
        response = self._call(f"{path}/invoice.pdf")
        self.assertEqual(response.status_code, 200, response.text[:300])
        self.assertEqual(response.headers["Content-Type"], "application/pdf")
        # Charges on an invoiced folio are refused.
        self._error(f"{path}/charges", 422, "validation_error", method="POST", body={"product_id": minibar["id"], "price_unit": 1})

    def test_bill_to_company_split_transfer_and_manager_corrections(self):
        reservation = self.stay()
        partners = self._ok("/bill-to-partners", params={"q": "Ethio"})["partners"]
        self.assertEqual([p["name"] for p in partners], ["Ethio Travel PLC"])
        company_folio = self._ok("/folios", status=201, method="POST", body={
            "reservation_id": reservation["id"], "partner_id": self.company.id, "route_room_charges": True,
        })["folio"]
        data = self.folios(reservation)
        self.assertEqual(data["room_folio_id"], company_folio["id"])
        self.assertEqual({n["folio_id"] for n in data["pending_nights"]}, {company_folio["id"]})
        guest_folio = next(f for f in data["folios"] if f["id"] != company_folio["id"])

        restaurant = self.services()["restaurant"]
        folio = self._ok(f"/folios/{guest_folio['id']}/charges", status=201, method="POST",
                         body={"product_id": restaurant["id"], "price_unit": 300, "quantity": 3, "description": "Dinner"})["folio"]
        dinner = folio["lines"][0]
        self.assertEqual(dinner["description"], "Dinner")
        split = self._ok(f"/folio-lines/{dinner['id']}/split", status=201, method="POST", body={"quantity": 1})
        self.assertEqual(split["folio"]["total"], folio["total"])
        moved = self._ok(f"/folios/{guest_folio['id']}/transfer", method="POST",
                         body={"line_ids": [split["new_line_id"]], "target_folio_id": company_folio["id"]})
        self.assertEqual(round(moved["folio"]["total"] + moved["target"]["total"], 2), folio["total"])

        # Manager only: voids, refunds, master folios, the master list and the dashboard.
        self._error(f"/folio-lines/{dinner['id']}/void", 403, "forbidden", method="POST", body={"reason": "Wrong room"})
        self._error(f"/folio-lines/{dinner['id']}/void", 400, "bad_request", user="rapi_manager", method="POST", body={})
        voided = self._ok(f"/folio-lines/{dinner['id']}/void", user="rapi_manager", method="POST", body={"reason": "Wrong room"})
        self.assertTrue(next(line for line in voided["folio"]["lines"] if line["id"] == dinner["id"])["voided"])
        self.assertEqual(voided["folio"]["total"], 0.0)
        self._ok(f"/folios/{guest_folio['id']}/payments", status=201, method="POST", body={"method": "cash", "amount": 100})
        self._error(f"/folios/{guest_folio['id']}/refunds", 403, "forbidden", method="POST", body={"method": "cash", "amount": 100})
        self._ok(f"/folios/{guest_folio['id']}/refunds", status=201, user="rapi_manager", method="POST",
                 body={"method": "cash", "amount": 100})
        master_body = {"property_id": self.property.id, "partner_id": self.company.id, "note": "Conference"}
        self._error("/folios", 403, "forbidden", method="POST", body=master_body)
        master = self._ok("/folios", status=201, user="rapi_manager", method="POST", body=master_body)["folio"]
        self.assertEqual(master["kind"], "master")
        self._error(f"/reservations/{reservation['id']}/room-folio", 403, "forbidden", method="POST", body={"folio_id": master["id"]})
        self._ok(f"/reservations/{reservation['id']}/room-folio", user="rapi_manager", method="POST", body={"folio_id": master["id"]})
        self._error("/folios", 403, "forbidden")
        masters = self._ok("/folios", user="rapi_manager", params={"state": "open"})["folios"]
        self.assertEqual([f["id"] for f in masters], [master["id"]])
        self._error(f"/folios/{master['id']}/invoice", 403, "forbidden", method="POST", body={})
        invoiced = self._ok(f"/folios/{master['id']}/invoice", user="rapi_manager", method="POST", body={})["folio"]
        self.assertEqual(invoiced["state"], "invoiced")
        self._error("/dashboard", 403, "forbidden", params={"property_id": self.property.id})
        dashboard = self._ok("/dashboard", user="rapi_manager", params={"property_id": self.property.id})
        self.assertEqual(dashboard["business_date"], TODAY.isoformat())
        self.assertEqual(set(dashboard["last_night"]), {
            "date_from", "date_to", "rooms_available", "rooms_sold", "occupancy", "adr", "revpar",
            "room_revenue", "total_revenue",
        })

    def test_dashboard_counts_posted_nights(self):
        self.stay(nights=2)
        self.set_today(TODAY + timedelta(days=1))
        self.env["hotel.reservation"]._cron_post_room_nights()
        last_night = self._ok("/dashboard", user="rapi_manager", params={"property_id": self.property.id})["last_night"]
        self.assertEqual((last_night["rooms_sold"], last_night["rooms_available"]), (1, 3))
        self.assertEqual(last_night["room_revenue"], 2371.55)  # 3000 incl. service charge and VAT
        self.assertEqual(last_night["adr"], 2371.55)

    def test_housekeeping_gets_403_everywhere(self):
        reservation = self._book(0, 1)
        folio_id = self.folios(reservation)["folios"][0]["id"]
        gets = [f"/reservations/{reservation['id']}/folios", f"/folios/{folio_id}", "/folios", "/services",
                "/payment-methods", "/bill-to-partners", f"/folios/{folio_id}/invoice.pdf"]
        for path in gets:
            with self.subTest(path=path):
                self._error(path, 403, "forbidden", user="rapi_housekeeping")
        self._error("/dashboard", 403, "forbidden", user="rapi_housekeeping", params={"property_id": self.property.id})
        posts = [(f"/folios/{folio_id}/payments", {"method": "cash", "amount": 1}),
                 (f"/folios/{folio_id}/charges", {"product_id": 1, "price_unit": 1}),
                 ("/folios", {"reservation_id": reservation["id"], "partner_id": self.company.id})]
        for path, body in posts:
            with self.subTest(path=path):
                self._error(path, 403, "forbidden", user="rapi_housekeeping", method="POST", body=body)

    def test_reference_data(self):
        methods = self._ok("/payment-methods")["payment_methods"]
        self.assertEqual([m["code"] for m in methods], ["cash", "telebirr", "cbe_birr", "card", "bank_transfer"])
        self.assertEqual([m["reference_required"] for m in methods], [False, True, True, True, True])
        services = self.services()
        self.assertEqual(set(services), {"restaurant", "minibar", "laundry"})
        self.assertFalse(services["laundry"]["service_charge"])
        self.assertNotIn("account", json.dumps(services))
