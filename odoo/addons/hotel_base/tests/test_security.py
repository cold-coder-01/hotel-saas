from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HotelBaseCase


@tagged("post_install", "-at_install")
class TestSecurity(HotelBaseCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.housekeeper = cls._user("sec_housekeeping", "group_hotel_housekeeping")
        cls.front_desk = cls._user("sec_front_desk", "group_hotel_front_desk")
        cls.manager = cls._user("sec_manager", "group_hotel_manager")
        cls.owner = cls._user("sec_owner", "group_hotel_owner")

    def test_group_hierarchy(self):
        self.assertTrue(self.owner.has_group("hotel_base.group_hotel_manager"))
        self.assertTrue(self.manager.has_group("hotel_base.group_hotel_front_desk"))
        self.assertTrue(self.manager.has_group("hotel_base.group_hotel_housekeeping"))
        self.assertFalse(self.front_desk.has_group("hotel_base.group_hotel_housekeeping"))

    def test_front_desk_can_change_room_state(self):
        room = self.room_101.with_user(self.front_desk)
        room.write({"housekeeping_state": "dirty", "is_out_of_order": True, "out_of_order_reason": "Leak"})
        self.assertEqual(self.room_101.housekeeping_state, "dirty")
        self.assertTrue(self.room_101.is_out_of_order)

    def test_front_desk_cannot_change_room_configuration(self):
        room = self.room_101.with_user(self.front_desk)
        with self.assertRaises(AccessError):
            room.write({"room_type_id": self.type_dlx.id})
        with self.assertRaises(AccessError):
            room.write({"housekeeping_state": "dirty", "name": "999"})
        with self.assertRaises(AccessError):
            room.action_archive()

    def test_front_desk_reads_but_cannot_create_configuration(self):
        env = self.env(user=self.front_desk)
        self.assertTrue(env["hotel.room"].search([("id", "=", self.room_101.id)]))
        self.assertTrue(env["hotel.rate.plan"].search([("id", "=", self.plan_bar.id)]))
        with self.assertRaises(AccessError):
            env["hotel.room.type"].create({"name": "X", "code": "X", "property_id": self.property.id})
        with self.assertRaises(AccessError):
            env["hotel.room"].create({"name": "999", "property_id": self.property.id, "room_type_id": self.type_std.id})

    def test_housekeeping_state_only_and_no_rate_plans(self):
        self.room_101.with_user(self.housekeeper).action_set_inspected()
        self.assertEqual(self.room_101.housekeeping_state, "inspected")
        with self.assertRaises(AccessError):
            self.room_101.with_user(self.housekeeper).write({"floor_id": self.floor_2.id})
        with self.assertRaises(AccessError):
            self.env(user=self.housekeeper)["hotel.rate.plan"].search([])

    def test_housekeeping_reads_property_counts_without_rate_plans(self):
        self.env.invalidate_all()
        prop = self.property.with_user(self.housekeeper)
        # Each count has its own compute, so none of these touches rate_plan_ids.
        self.assertEqual((prop.floor_count, prop.room_type_count, prop.room_count), (2, 2, 3))
        # Rate-plan fields are Front Desk and above: left out of reads for Housekeeping.
        self.assertNotIn("rate_plan_count", prop.fields_get())
        self.assertNotIn("rate_plan_ids", prop.read()[0])
        with self.assertRaises(AccessError):
            prop.rate_plan_count

    def test_front_desk_reads_rate_plan_count(self):
        self.env.invalidate_all()
        self.assertEqual(self.property.with_user(self.front_desk).rate_plan_count, 1)

    def test_sudo_bypasses_room_field_whitelist(self):
        # Later modules write room fields from trusted code, e.g. check-out marks the room dirty.
        room = self.room_101.with_user(self.housekeeper).sudo()
        room.write({"housekeeping_state": "dirty", "notes": "Late check-out", "sequence": 5})
        self.assertEqual(self.room_101.notes, "Late check-out")
        self.assertEqual(self.room_101.sequence, 5)

    def test_manager_configures_but_cannot_delete(self):
        env = self.env(user=self.manager)
        room = env["hotel.room"].create({
            "name": "103", "property_id": self.property.id, "floor_id": self.floor_1.id,
            "room_type_id": self.type_std.id,
        })
        room.write({"room_type_id": self.type_dlx.id})
        room.action_archive()
        self.assertFalse(room.active)
        with self.assertRaises(AccessError):
            room.unlink()
        with self.assertRaises(AccessError):
            self.plan_bar.with_user(self.manager).unlink()

    def test_owner_can_delete(self):
        self.room_102.with_user(self.owner).unlink()
        self.assertFalse(self.room_102.exists())
        self.env["hotel.amenity"].with_user(self.owner).create({"name": "Temp"}).unlink()
