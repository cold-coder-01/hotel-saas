from odoo.tests import tagged

from odoo.addons.hotel_reservation.models.exceptions import NoAvailabilityError

from .common import ReservationCase, day


@tagged("post_install", "-at_install")
class TestAvailability(ReservationCase):
    """available = active rooms - holding stays (assigned or not) - blocks, per room type and night."""

    def _nights(self, room_type, date_from, date_to):
        return self.property._availability(date_from, date_to, room_type)[room_type.id]

    def test_counts_per_night(self):
        self.make_reservation(0, 2, [self.type_std], confirm=True)               # unassigned
        self.make_reservation(1, 2, [(self.type_std, self.room_101)], confirm=True)
        self.make_reservation(0, 3, [self.type_std])                              # draft: not counted
        self.env["hotel.room.block"].create({"room_id": self.room_201.id, "reason": "Leak", "date_from": day(1), "date_to": day(2)})
        std = self._nights(self.type_std, day(0), day(4))
        self.assertEqual([(n["date"], n["total"], n["booked"], n["blocked"], n["available"]) for n in std], [
            (day(0), 2, 1, 0, 1), (day(1), 2, 2, 0, 0), (day(2), 2, 1, 0, 1), (day(3), 2, 0, 0, 2),
        ])
        dlx = self._nights(self.type_dlx, day(0), day(3))
        self.assertEqual([n["available"] for n in dlx], [1, 0, 1])

    def test_archived_rooms_and_other_properties_dont_count(self):
        self.room_102.sudo().active = False
        other = self.env["hotel.property"].create({"name": "Other", "code": "OT"})
        other_type = self.env["hotel.room.type"].create({"name": "Std", "code": "STD", "property_id": other.id})
        self.env["hotel.room"].create({"name": "X1", "property_id": other.id, "room_type_id": other_type.id})
        self.assertEqual([n["total"] for n in self._nights(self.type_std, day(0), day(2))], [1, 1])

    def test_cannot_confirm_beyond_availability(self):
        self.make_reservation(0, 2, [self.type_std, self.type_std], confirm=True)   # both Standard rooms, unassigned
        third = self.make_reservation(1, 2, [self.type_std])
        with self.assertRaises(NoAvailabilityError) as error:
            third.action_confirm()
        self.assertIn("Standard", str(error.exception))
        # The next night after both leave is free again.
        self.make_reservation(2, 1, [self.type_std], confirm=True)

    def test_extending_into_a_full_night_fails(self):
        self.make_reservation(2, 1, [self.type_std, self.type_std], confirm=True)
        reservation = self.make_reservation(0, 2, [self.type_std], confirm=True)
        with self.assertRaises(NoAvailabilityError):
            reservation.departure_date = day(3)

    def test_block_on_a_sold_out_type_fails(self):
        self.make_reservation(0, 2, [self.type_dlx], confirm=True)  # the only Deluxe, unassigned
        with self.assertRaises(NoAvailabilityError):
            self.env["hotel.room.block"].create({"room_id": self.room_201.id, "reason": "AC", "date_from": day(1), "date_to": day(3)})

    def test_adding_a_room_to_a_confirmed_reservation_checks_availability(self):
        self.make_reservation(0, 2, [self.type_dlx], confirm=True)
        reservation = self.make_reservation(0, 2, [self.type_std], confirm=True)
        with self.assertRaises(NoAvailabilityError):
            reservation.write({"line_ids": [(0, 0, {"room_type_id": self.type_dlx.id})]})

    def test_inventory_changes_lock_the_room_type(self):
        before = self.type_std.inventory_seq
        self.make_reservation(0, 2, [self.type_std], confirm=True)
        self.type_std.invalidate_recordset(["inventory_seq"])
        self.assertGreater(self.type_std.inventory_seq, before)
