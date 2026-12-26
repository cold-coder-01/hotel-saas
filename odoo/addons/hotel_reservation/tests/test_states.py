from itertools import product

from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.hotel_reservation.models.hotel_reservation import HOLDING_STATES, STATES, TRANSITIONS

from .common import ReservationCase, day


@tagged("post_install", "-at_install")
class TestStatusAndHolds(ReservationCase):
    """Every status change goes through _set_state, which sets holds_inventory with it."""

    def _holds(self, reservation):
        return set(reservation.line_ids.mapped("holds_inventory"))

    def _check(self, reservation, state):
        self.assertEqual(reservation.state, state)
        self.assertEqual(self._holds(reservation), {state in HOLDING_STATES})
        self.assert_holds_consistent()

    def test_confirm(self):
        reservation = self.make_reservation(0, 2, [self.type_std, self.type_dlx])
        self._check(reservation, "draft")
        reservation.action_confirm()
        self._check(reservation, "confirmed")

    def test_cancel_from_draft_and_confirmed(self):
        draft = self.make_reservation(0, 2)
        draft.action_cancel("Changed plans")
        self._check(draft, "cancelled")
        self.assertEqual(draft.cancel_reason, "Changed plans")
        confirmed = self.make_reservation(0, 2, confirm=True)
        confirmed.action_cancel()
        self._check(confirmed, "cancelled")
        self.assertFalse(confirmed.night_ids)

    def test_no_show(self):
        reservation = self.make_reservation(0, 2, confirm=True)
        reservation.action_no_show()
        self._check(reservation, "no_show")

    def test_check_in_and_check_out(self):
        reservation = self.make_reservation(0, 2, [(self.type_std, self.room_102)], confirm=True)
        reservation.action_check_in()
        self._check(reservation, "checked_in")
        self.set_today(reservation.departure_date)
        reservation.action_check_out()
        self._check(reservation, "checked_out")

    def test_reset_to_draft(self):
        for offset, prepare in ((0, "confirmed"), (3, "cancelled"), (6, "no_show")):
            with self.subTest(start=prepare):
                reservation = self.make_reservation(offset, 2, confirm=True)
                self.set_today(reservation.arrival_date)  # no-show needs the arrival date
                if prepare == "cancelled":
                    reservation.action_cancel("x")
                elif prepare == "no_show":
                    reservation.action_no_show()
                reservation.action_reset_to_draft()
                self._check(reservation, "draft")
                self.assertFalse(reservation.night_ids)
                self.assertFalse(reservation.cancel_reason)
                reservation.action_confirm()  # and it can be confirmed again
                self._check(reservation, "confirmed")

    def test_every_transition_not_in_the_table_is_refused(self):
        reservation = self.make_reservation(0, 2)
        for old, new in product(dict(STATES), dict(STATES)):
            if new in TRANSITIONS[old]:
                continue
            with self.subTest(old=old, new=new):
                # Put the record in `old` directly (test only), then try the move.
                reservation.with_context(hotel_reservation_set_state=True).write({"state": old})
                with self.assertRaises(UserError):
                    reservation._set_state(new)

    def test_status_and_holds_cannot_be_written_directly(self):
        reservation = self.make_reservation(0, 2)
        with self.assertRaises(UserError):
            reservation.write({"state": "confirmed"})
        with self.assertRaises(UserError):
            reservation.line_ids.write({"holds_inventory": True})
        with self.assertRaises(UserError):
            reservation.line_ids.occupancy_id.write({"holds_inventory": True})
        with self.assertRaises(UserError):
            self.env["hotel.reservation"].create({
                "property_id": self.property.id, "partner_id": self.guest.id, "rate_plan_id": self.plan_bar.id,
                "arrival_date": reservation.arrival_date, "departure_date": reservation.departure_date, "state": "confirmed",
            })

    def test_lines_added_later_follow_the_status(self):
        reservation = self.make_reservation(0, 2, confirm=True)
        reservation.write({"line_ids": [(0, 0, {"room_type_id": self.type_dlx.id})]})
        self._check(reservation, "confirmed")
        self.assertEqual(len(reservation.night_ids), 4)

    def test_holds_consistent_across_many_reservations(self):
        self.make_reservation(0, 1)
        self.make_reservation(0, 1, confirm=True).action_cancel()
        self.make_reservation(0, 1, confirm=True).action_no_show()
        checked = self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        checked.action_check_in()
        self.make_reservation(3, 2, [self.type_dlx], confirm=True)
        self.env["hotel.room.block"].create({"room_id": self.room_201.id, "reason": "Leak", "date_from": day(2), "date_to": day(3)})
        self.assert_holds_consistent()
