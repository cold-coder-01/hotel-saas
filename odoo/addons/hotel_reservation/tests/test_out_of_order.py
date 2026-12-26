from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged


from .common import ReservationCase, day

@tagged("post_install", "-at_install")
class TestOutOfOrder(ReservationCase):
    """A room is out of order when a block covers today; the room's flag mirrors the blocks."""

    def _blocks(self, room):
        return self.env["hotel.room.block"].search([("room_id", "=", room.id)])

    def test_marking_a_room_creates_a_block(self):
        room = self.room_101.with_user(self.housekeeping)
        room.write({"is_out_of_order": True, "out_of_order_reason": "  Leak  "})
        block = self._blocks(self.room_101)
        self.assertEqual((block.date_from, block.date_to, block.reason), (day(0), day(1), "Leak"))
        self.assertTrue(self.room_101.is_out_of_order)
        self.assertEqual((self.room_101.out_of_order_reason, self.room_101.out_of_order_until), ("Leak", day(1)))

    def test_until_and_reason_update_the_current_block(self):
        self.room_101.write({"is_out_of_order": True, "out_of_order_reason": "Leak", "out_of_order_until": day(5)})
        self.room_101.write({"out_of_order_reason": "Plumber on Thursday"})
        block = self._blocks(self.room_101)
        self.assertEqual((len(block), block.date_to, self.room_101.out_of_order_reason), (1, day(5), "Plumber on Thursday"))

    def test_back_in_order_ends_the_block(self):
        self.room_101.write({"is_out_of_order": True, "out_of_order_reason": "Leak"})
        self.room_101.write({"is_out_of_order": False})
        self.assertFalse(self._blocks(self.room_101))  # it started today: removed
        self.assertEqual((self.room_101.is_out_of_order, self.room_101.out_of_order_reason), (False, False))
        old = self.env["hotel.room.block"].create({"room_id": self.room_102.id, "reason": "AC", "date_from": day(-3), "date_to": day(4)})
        self.room_102.write({"is_out_of_order": False})
        self.assertEqual(old.date_to, day(0))  # kept as history, ends today
        self.assertFalse(self.room_102.is_out_of_order)

    def test_reason_is_required(self):
        with self.assertRaises(ValidationError):
            self.room_101.write({"is_out_of_order": True})
        with self.assertRaises(ValidationError):
            self.room_101.write({"is_out_of_order": True, "out_of_order_reason": "   "})

    def test_flag_follows_blocks_over_time(self):
        self.env["hotel.room.block"].create({"room_id": self.room_101.id, "reason": "Paint", "date_from": day(1), "date_to": day(2)})
        self.assertFalse(self.room_101.is_out_of_order)
        self.set_today(day(1))
        self.env["hotel.room"]._cron_sync_out_of_order()
        self.assertEqual((self.room_101.is_out_of_order, self.room_101.out_of_order_reason), (True, "Paint"))
        self.set_today(day(2))
        self.env["hotel.room"]._cron_sync_out_of_order()
        self.assertFalse(self.room_101.is_out_of_order)

    def test_cannot_block_an_occupied_room(self):
        reservation = self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        reservation.action_check_in()
        with self.assert_room_taken():
            self.room_101.write({"is_out_of_order": True, "out_of_order_reason": "Leak"})
        self.assertFalse(self.room_101.is_out_of_order)

    def test_housekeeping_changes_blocks_but_never_stays(self):
        stay = self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        Block = self.env["hotel.room.block"].with_user(self.housekeeping)
        block = Block.create({"room_id": self.room_102.id, "reason": "Leak", "date_from": day(2), "date_to": day(4)})
        block.write({"date_to": day(5)})
        block.unlink()
        occupancy = stay.line_ids.occupancy_id.with_user(self.housekeeping)
        self.assertTrue(occupancy.read(["room_id", "date_from"]))  # rooms and dates only, no guest data
        with self.assertRaises(AccessError):
            occupancy.write({"date_to": day(3)})
        with self.assertRaises(AccessError):
            occupancy.unlink()
