from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import ReservationCase


@tagged("post_install", "-at_install")
class TestReservationSecurity(ReservationCase):

    def test_housekeeping_never_sees_reservations_or_registration(self):
        for model in ("hotel.reservation", "hotel.reservation.line", "hotel.reservation.night"):
            with self.subTest(model=model), self.assertRaises(AccessError):
                self.env[model].with_user(self.housekeeping).search([])
        with self.assertRaises(AccessError):
            self.guest.with_user(self.housekeeping).read(["hotel_id_number"])
        # The guest's name is a normal contact field (everyone reads contacts); the ID data is not.
        fields = self.env["res.partner"].with_user(self.housekeeping).fields_get()
        for name in ("hotel_nationality_id", "hotel_id_type", "hotel_id_number"):
            self.assertNotIn(name, fields)

    def test_front_desk_reads_registration_and_books(self):
        guest = self.guest.with_user(self.front_desk)
        self.assertEqual(guest.hotel_id_number, "1234 5678 9012")
        reservation = self.make_reservation(0, 2, confirm=True, env=self.env(user=self.front_desk))
        self.assertEqual(reservation.state, "confirmed")
        self.assertTrue(reservation.night_ids.mapped("price"))

    def test_guest_create_and_update_through_the_whitelist(self):
        Partner = self.env["res.partner"].with_user(self.front_desk)
        guest = Partner._hotel_guest_create({"name": " Sara Tesfaye ", "phone": "+251922000000"})
        self.assertEqual((guest.name, guest.hotel_nationality_id), ("Sara Tesfaye", self.env.ref("base.et")))
        guest._hotel_guest_update({"hotel_id_type": "kebele", "hotel_id_number": "AA-77"})
        self.assertEqual(guest.hotel_id_type, "kebele")
        with self.assertRaises(ValidationError):
            Partner._hotel_guest_create({"name": "X", "is_company": True})
        with self.assertRaises(AccessError):
            self.env["res.partner"].with_user(self.housekeeping)._hotel_guest_create({"name": "Y"})
        with self.assertRaises(AccessError):
            self.env.company.partner_id.with_user(self.front_desk)._hotel_guest_update({"name": "Hacked"})

    def test_only_owner_deletes_reservations(self):
        reservation = self.make_reservation(0, 2)
        with self.assertRaises(AccessError):
            reservation.with_user(self.front_desk).unlink()
        with self.assertRaises(AccessError):
            reservation.with_user(self.manager).unlink()
        owner = self._user("res_owner", "group_hotel_owner")
        occupancy = reservation.line_ids.occupancy_id
        reservation.with_user(owner).unlink()
        self.assertFalse(reservation.exists())
        self.assertFalse(occupancy.exists(), "the stay's occupancy row must go with the reservation")
        confirmed = self.make_reservation(0, 2, confirm=True)
        with self.assertRaises(UserError):
            confirmed.with_user(owner).unlink()

    def test_nightly_prices_are_read_only_for_staff(self):
        reservation = self.make_reservation(0, 2, confirm=True)
        with self.assertRaises(AccessError):
            reservation.night_ids.with_user(self.manager).write({"price": 1})

    def test_other_company_reservations_are_invisible(self):
        company_b = self.env["res.company"].create({"name": "Other Hotel PLC"})
        prop_b = self.env["hotel.property"].create({"name": "Other", "code": "OB", "company_id": company_b.id})
        type_b = self.env["hotel.room.type"].create({"name": "Std", "code": "STD", "property_id": prop_b.id, "base_rate": 100})
        self.env["hotel.room"].create({"name": "B1", "property_id": prop_b.id, "room_type_id": type_b.id})
        plan_b = self.env["hotel.rate.plan"].create({"name": "BAR", "code": "BAR", "property_id": prop_b.id,
                                                      "line_ids": [(0, 0, {"room_type_id": type_b.id})]})
        other = self.env["hotel.reservation"].create({
            "property_id": prop_b.id, "partner_id": self.guest.id, "rate_plan_id": plan_b.id,
            "arrival_date": "2027-01-04", "departure_date": "2027-01-05", "line_ids": [(0, 0, {"room_type_id": type_b.id})],
        })
        visible = self.env["hotel.reservation"].with_user(self.front_desk).search([])
        self.assertNotIn(other, visible)
