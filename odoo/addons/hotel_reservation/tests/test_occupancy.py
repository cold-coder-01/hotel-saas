import psycopg2.errors

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger


from .common import ReservationCase, day

@tagged("post_install", "-at_install")
class TestRoomExclusion(ReservationCase):
    """A room can never be taken twice for a night: PostgreSQL's exclusion constraint."""

    def test_constraint_is_in_the_database(self):
        self.env.cr.execute("""
            SELECT pg_get_constraintdef(oid) FROM pg_constraint
             WHERE conrelid = 'hotel_room_occupancy'::regclass AND conname = 'hotel_room_occupancy_room_no_overlap'
        """)
        definition = self.env.cr.fetchone()[0]
        self.assertIn("EXCLUDE USING gist", definition)
        self.assertIn("holds_inventory", definition)
        self.env.cr.execute("SELECT 1 FROM pg_extension WHERE extname = 'btree_gist'")
        self.assertTrue(self.env.cr.fetchone())

    def test_same_room_overlapping_nights_rejected(self):
        self.make_reservation(0, 3, [(self.type_std, self.room_101)], confirm=True)
        other = self.make_reservation(2, 2, [(self.type_std, self.room_101)])
        with self.assert_room_taken() as error:
            other.action_confirm()
        self.assertIn("101", str(error.exception))

    def test_back_to_back_stays_share_the_departure_day(self):
        self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        second = self.make_reservation(2, 2, [(self.type_std, self.room_101)], confirm=True)
        self.assertEqual(second.state, "confirmed")

    def test_different_rooms_same_nights(self):
        self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        second = self.make_reservation(0, 2, [(self.type_std, self.room_102)], confirm=True)
        self.assertEqual(second.state, "confirmed")

    def test_assigning_a_taken_room_to_a_confirmed_stay(self):
        self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        other = self.make_reservation(1, 2, [self.type_std], confirm=True)
        with self.assert_room_taken():
            other.line_ids.room_id = self.room_101

    def test_non_holding_statuses_never_block_a_room(self):
        draft = self.make_reservation(0, 2, [(self.type_std, self.room_101)])
        cancelled = self.make_reservation(0, 2, [(self.type_std, self.room_101)])
        cancelled.action_cancel()
        no_show = self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        no_show.action_no_show()
        taken = self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        self.assertEqual((draft.state, cancelled.state, no_show.state, taken.state),
                         ("draft", "cancelled", "no_show", "confirmed"))
        # ...but the draft can't be confirmed into the taken room.
        with self.assert_room_taken():
            draft.action_confirm()

    def test_block_and_stay_exclude_each_other(self):
        self.make_reservation(1, 2, [(self.type_std, self.room_101)], confirm=True)
        with self.assert_room_taken():
            self.env["hotel.room.block"].create({"room_id": self.room_101.id, "reason": "Paint", "date_from": day(2), "date_to": day(5)})
        self.env["hotel.room.block"].create({"room_id": self.room_102.id, "reason": "Paint", "date_from": day(2), "date_to": day(5)})
        with self.assert_room_taken():
            self.make_reservation(0, 3, [(self.type_std, self.room_102)], confirm=True)

    def test_database_rejects_overlap_without_the_orm(self):
        # The guarantee is PostgreSQL's, not Python's: a raw insert is refused too.
        stay = self.make_reservation(0, 3, [(self.type_std, self.room_101)], confirm=True)
        occupancy = stay.line_ids.occupancy_id
        with self.assertRaises(psycopg2.errors.ExclusionViolation), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self.env.cr.execute("""
                INSERT INTO hotel_room_occupancy (kind, property_id, company_id, room_type_id, room_id, date_from, date_to, holds_inventory)
                VALUES ('stay', %s, %s, %s, %s, %s, %s, true)
            """, [occupancy.property_id.id, occupancy.company_id.id, occupancy.room_type_id.id, self.room_101.id, day(2), day(4)])

    def test_room_must_match_type_and_property(self):
        with self.assertRaises(ValidationError):
            self.make_reservation(0, 2, [(self.type_std, self.room_201)])

    def test_reservation_needs_one_night_and_an_adult(self):
        with self.assertRaises(Exception), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self.make_reservation(0, 0)
        with self.assertRaises(Exception), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self.make_reservation(0, 2, adults=0)

    def test_guests_must_fit_the_rooms(self):
        with self.assertRaises(ValidationError):
            self.make_reservation(0, 2, [self.type_std], adults=3)
        two_rooms = self.make_reservation(0, 2, [self.type_std, self.type_std], adults=3)
        self.assertEqual(two_rooms.adults, 3)

    def test_lines_stay_within_the_stay(self):
        reservation = self.make_reservation(0, 2)
        with self.assertRaises(ValidationError):
            reservation.line_ids.write({"date_to": day(3)})
