from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import ReservationCase, day


@tagged("post_install", "-at_install")
class TestCheckInOut(ReservationCase):

    def _as_front_desk(self, reservation):
        return reservation.with_user(self.front_desk)

    def test_check_in_assigns_a_clean_or_inspected_room(self):
        for state, room in (("clean", self.room_101), ("inspected", self.room_102)):
            with self.subTest(state=state):
                room.housekeeping_state = state
                reservation = self._as_front_desk(self.make_reservation(0, 2, confirm=True))
                reservation.action_check_in({reservation.line_ids: room.with_user(self.front_desk)})
                self.assertEqual((reservation.state, reservation.line_ids.room_id), ("checked_in", room))
                self.assertTrue(reservation.checked_in_at)

    def test_check_in_refuses_a_dirty_room(self):
        self.room_101.housekeeping_state = "dirty"
        reservation = self.make_reservation(0, 2, confirm=True)
        with self.assertRaisesRegex(UserError, "dirty"):
            reservation.action_check_in({reservation.line_ids: self.room_101})

    def test_check_in_refuses_another_room_type(self):
        reservation = self.make_reservation(0, 2, confirm=True)
        with self.assertRaises(ValidationError):
            reservation.action_check_in({reservation.line_ids: self.room_201})

    def test_check_in_refuses_an_out_of_order_room(self):
        self.room_101.write({"is_out_of_order": True, "out_of_order_reason": "Leak"})
        reservation = self.make_reservation(0, 2, confirm=True)
        with self.assert_room_taken():  # the block holds the room
            reservation.action_check_in({reservation.line_ids: self.room_101})

    def test_check_in_needs_every_room_assigned(self):
        reservation = self.make_reservation(0, 2, [self.type_std, self.type_dlx], confirm=True)
        with self.assertRaisesRegex(UserError, "Assign a room"):
            reservation.action_check_in({reservation.line_ids[0]: self.room_101})

    def test_check_in_only_confirmed_and_within_the_stay(self):
        draft = self.make_reservation(0, 2, [(self.type_std, self.room_101)])
        with self.assertRaises(UserError):
            draft.action_check_in()
        future = self.make_reservation(1, 2, [(self.type_std, self.room_102)], confirm=True)
        with self.assertRaisesRegex(UserError, "arrival date"):
            future.action_check_in()
        self.set_today(day(3))  # departure day
        with self.assertRaisesRegex(UserError, "arrival date"):
            future.action_check_in()
        self.set_today(day(2))  # late arrival, still within the stay
        future.action_check_in()
        self.assertEqual(future.state, "checked_in")

    def test_check_in_needs_the_guest_registration(self):
        guest = self.env["res.partner"].create({"name": "No ID Yet"})
        reservation = self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True, partner_id=guest.id)
        with self.assertRaises(UserError) as error:
            reservation.action_check_in()
        for label in ("nationality", "ID type", "ID number"):
            self.assertIn(label, str(error.exception))
        guest.write({"hotel_nationality_id": self.env.ref("base.ke").id, "hotel_id_type": "passport", "hotel_id_number": "AK123"})
        reservation.action_check_in()
        self.assertEqual(reservation.state, "checked_in")

    def test_booking_needs_no_registration(self):
        guest = self.env["res.partner"].create({"name": "Phone Booking"})
        reservation = self.make_reservation(3, 2, confirm=True, partner_id=guest.id)
        self.assertEqual(reservation.state, "confirmed")

    def test_check_out_on_the_departure_day(self):
        reservation = self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        reservation.action_check_in()
        self.set_today(day(2))
        reservation.action_check_out()
        self.assertEqual((reservation.state, self.room_101.housekeeping_state), ("checked_out", "dirty"))
        self.assertEqual((reservation.departure_date, len(reservation.night_ids)), (day(2), 2))
        self.assertTrue(reservation.checked_out_at)

    def test_early_check_out_frees_the_remaining_nights(self):
        reservation = self.make_reservation(0, 4, [(self.type_std, self.room_101)], confirm=True)
        reservation.action_check_in()
        self.set_today(day(1))
        reservation.action_check_out()
        self.assertEqual((reservation.departure_date, reservation.line_ids.date_to), (day(1), day(1)))
        self.assertEqual(reservation.night_ids.mapped("date"), [day(0)])
        # The room is free again from tonight.
        next_guest = self.make_reservation(1, 3, [(self.type_std, self.room_101)], confirm=True)
        self.assertEqual(next_guest.state, "confirmed")

    def test_same_day_check_out_keeps_one_night(self):
        reservation = self.make_reservation(0, 3, [(self.type_std, self.room_101)], confirm=True)
        reservation.action_check_in()
        reservation.action_check_out()
        self.assertEqual((reservation.departure_date, len(reservation.night_ids)), (day(1), 1))

    def test_no_show_only_from_the_arrival_date(self):
        reservation = self.make_reservation(1, 2, confirm=True)
        with self.assertRaises(UserError):
            reservation.action_no_show()
        self.set_today(day(1))
        reservation.action_no_show()
        self.assertEqual(reservation.state, "no_show")

    def test_move_room_mid_stay_keeps_prices(self):
        reservation = self.make_reservation(0, 3, [(self.type_std, self.room_101)], confirm=True)
        prices = reservation.night_ids.sorted("date").mapped("price")
        reservation.action_check_in()
        self.set_today(day(1))
        new_line = reservation.action_move_room(reservation.line_ids, self.room_102, day(1))
        old_line = reservation.line_ids - new_line
        self.assertEqual((old_line.room_id, old_line.date_from, old_line.date_to), (self.room_101, day(0), day(1)))
        self.assertEqual((new_line.room_id, new_line.date_from, new_line.date_to), (self.room_102, day(1), day(3)))
        self.assertEqual(reservation.night_ids.sorted("date").mapped("price"), prices)
        self.assertEqual(new_line.night_ids.mapped("date"), [day(1), day(2)])
        self.assertEqual(self.room_101.housekeeping_state, "dirty")
        # Checking out ends the stay in the new room.
        self.set_today(day(3))
        reservation.action_check_out()
        self.assertEqual(self.room_102.housekeeping_state, "dirty")
