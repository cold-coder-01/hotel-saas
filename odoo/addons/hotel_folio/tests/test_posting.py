import psycopg2

from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import FolioCase, day


@tagged("post_install", "-at_install")
class TestRoomNightPosting(FolioCase):

    def room_lines(self, reservation):
        return self.env["hotel.folio.line"].search([("reservation_id", "=", reservation.id), ("kind", "=", "room")])

    def test_confirmation_opens_a_folio_billed_to_the_guest(self):
        reservation = self.make_reservation(confirm=False)
        self.assertFalse(reservation.folio_ids)
        reservation.action_confirm()
        folio = reservation.folio_ids
        self.assertEqual((folio.kind, folio.state, folio.partner_id), ("stay", "open", self.guest))
        self.assertEqual(reservation.room_folio_id, folio)
        self.assertTrue(folio.name.startswith("FOL/"))
        reservation.action_reset_to_draft()
        reservation.action_confirm()
        self.assertEqual(reservation.folio_ids, folio, "confirming again reuses the folio")

    def test_nightly_posting_posts_each_night_once(self):
        reservation = self.stay(nights=3)
        self.set_today(day(1))
        self.env["hotel.reservation"]._cron_post_room_nights()
        self.assertEqual(self.room_lines(reservation).mapped("date"), [day(0)])
        self.env["hotel.reservation"]._cron_post_room_nights()
        self.assertEqual(len(self.room_lines(reservation)), 1, "running the job again posts nothing")
        reservation._post_room_nights(day(3))
        self.assertEqual(len(self.room_lines(reservation)), 1, "an in-house guest's future nights are never posted")
        self.set_today(day(3))
        self.env["hotel.reservation"]._cron_post_room_nights()
        lines = self.room_lines(reservation)
        self.assertEqual(lines.mapped("date"), [day(0), day(1), day(2)])
        self.assertEqual(lines.reservation_night_id, reservation.night_ids)
        self.assertEqual(lines.mapped("price_unit"), reservation.night_ids.mapped("price"))

    def test_posted_price_is_the_confirmed_snapshot(self):
        reservation = self.stay(nights=1)
        self.set_today(day(1))
        self.plan_bar.line_ids.filtered(lambda l: l.room_type_id == self.type_std).weekday_price = 9999
        reservation._post_room_nights(day(1))
        self.assertEqual(self.room_lines(reservation).price_unit, 3000.0)

    def test_a_night_can_not_be_posted_twice(self):
        reservation = self.stay(nights=1)
        self.set_today(day(1))
        lines = reservation._post_room_nights(day(1))
        vals = reservation._room_charge_vals(lines.reservation_night_id, reservation.room_folio_id)
        with self.assertRaises(psycopg2.errors.UniqueViolation), mute_logger("odoo.sql_db"):
            self.env["hotel.folio.line"].create(vals)
            self.env.flush_all()

    def test_check_out_posts_the_remaining_nights(self):
        reservation = self.stay(nights=2)
        self.set_today(day(2))
        folio = reservation.room_folio_id
        self.assertEqual([c["night"].date for c in reservation._pending_room_charges()], [day(0), day(1)])
        self.assertEqual(sum(c["price_total"] for c in reservation._pending_room_charges()), 6000.0)
        self.pay(folio, 6000.0)
        reservation.with_user(self.front_desk).action_check_out()
        self.assertEqual(self.room_lines(reservation).mapped("date"), [day(0), day(1)])
        self.assertEqual(folio.state, "invoiced")

    def test_early_departure_posts_only_the_nights_stayed(self):
        reservation = self.stay(nights=4)
        self.set_today(day(1))
        self.assertEqual(len(reservation._pending_room_charges()), 1, "leaving today keeps one night")
        self.pay(reservation.room_folio_id, 3000.0)
        reservation.with_user(self.front_desk).action_check_out()
        self.assertEqual(reservation.departure_date, day(1))
        self.assertEqual(self.room_lines(reservation).mapped("date"), [day(0)])

    def test_same_day_departure_still_charges_one_night(self):
        reservation = self.stay(nights=2)
        self.pay(reservation.room_folio_id, 3000.0)
        reservation.with_user(self.front_desk).action_check_out()
        self.assertEqual(self.room_lines(reservation).mapped("date"), [day(0)])

    def test_room_move_keeps_posted_nights(self):
        reservation = self.stay(nights=3)
        self.set_today(day(1))
        reservation._post_room_nights()
        self.room_102.housekeeping_state = "clean"
        reservation.action_move_room(reservation.line_ids, self.room_102, day(1))
        self.set_today(day(3))
        reservation._post_room_nights()
        lines = self.room_lines(reservation)
        self.assertEqual(len(lines), 3)
        self.assertIn("101", lines[0].name)
        self.assertIn("102", lines[2].name)

    def test_routing_room_charges_to_a_company_folio(self):
        reservation = self.stay(nights=2)
        company_folio = self.env["hotel.folio"].with_user(self.front_desk)._hotel_create(self.travel_co, reservation=reservation)
        reservation.with_user(self.front_desk).action_route_room_charges(company_folio)
        self.set_today(day(2))
        reservation._post_room_nights()
        self.assertEqual(self.room_lines(reservation).folio_id, company_folio)
        self.assertEqual(len(reservation.folio_ids), 2)
