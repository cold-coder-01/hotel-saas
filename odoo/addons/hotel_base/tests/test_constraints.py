from datetime import date

from psycopg2 import IntegrityError

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import HotelBaseCase


@tagged("post_install", "-at_install")
class TestConstraints(HotelBaseCase):

    def _assert_db_rejects(self, func):
        """A models.Constraint violation surfaces as IntegrityError when flushed."""
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            func()
            self.env.flush_all()

    def _other_property(self):
        return self.env["hotel.property"].create({"name": "Other Hotel", "code": "OH"})

    def test_room_number_unique_per_property(self):
        self._assert_db_rejects(lambda: self.env["hotel.room"].create({
            "name": "101", "property_id": self.property.id, "room_type_id": self.type_std.id,
        }))

    def test_room_number_unique_includes_archived(self):
        self.room_101.action_archive()
        self.env.flush_all()
        self._assert_db_rejects(lambda: self.env["hotel.room"].create({
            "name": "101", "property_id": self.property.id, "room_type_id": self.type_std.id,
        }))

    def test_room_number_reusable_in_other_property(self):
        other = self._other_property()
        other_type = self.env["hotel.room.type"].create({"name": "Std", "code": "STD", "property_id": other.id})
        room = self.env["hotel.room"].create({"name": "101", "property_id": other.id, "room_type_id": other_type.id})
        self.env.flush_all()
        self.assertEqual(room.name, "101")
        self.assertEqual(other_type.code, "STD")

    def test_room_type_code_unique_per_property(self):
        self._assert_db_rejects(lambda: self.env["hotel.room.type"].create({
            "name": "Standard bis", "code": "STD", "property_id": self.property.id,
        }))

    def test_floor_name_unique_per_property(self):
        self._assert_db_rejects(lambda: self.env["hotel.floor"].create({
            "name": "Floor 1", "property_id": self.property.id,
        }))

    def test_room_floor_and_type_must_match_property(self):
        other = self._other_property()
        other_floor = self.env["hotel.floor"].create({"name": "Floor 1", "property_id": other.id})
        other_type = self.env["hotel.room.type"].create({"name": "Std", "code": "STD", "property_id": other.id})
        with self.assertRaises(ValidationError):
            self.room_101.floor_id = other_floor
        with self.assertRaises(ValidationError):
            self.room_101.room_type_id = other_type

    def test_room_without_floor_allowed(self):
        room = self.env["hotel.room"].create({
            "name": "Bungalow 1", "property_id": self.property.id, "room_type_id": self.type_std.id,
        })
        self.assertFalse(room.floor_id)

    def test_capacity_checks(self):
        self._assert_db_rejects(lambda: self.type_std.write({"max_adults": 0}))
        self._assert_db_rejects(lambda: self.type_std.write({"max_children": -1}))
        self._assert_db_rejects(lambda: self.type_std.write({"base_rate": -1}))

    def test_rate_plan_dates(self):
        self._assert_db_rejects(lambda: self.plan_bar.write({
            "date_from": date(2027, 2, 1), "date_to": date(2027, 1, 1),
        }))

    def test_rate_plan_one_line_per_room_type(self):
        self._assert_db_rejects(lambda: self.env["hotel.rate.plan.line"].create({
            "rate_plan_id": self.plan_bar.id, "room_type_id": self.type_std.id, "weekday_price": 1,
        }))

    def test_rate_plan_line_room_type_from_same_property(self):
        other = self._other_property()
        other_type = self.env["hotel.room.type"].create({"name": "Std", "code": "STD", "property_id": other.id})
        with self.assertRaises(ValidationError):
            self.env["hotel.rate.plan.line"].create({
                "rate_plan_id": self.plan_bar.id, "room_type_id": other_type.id,
            })

    def test_rate_plan_line_defaults_to_base_rate(self):
        plan = self.env["hotel.rate.plan"].create({
            "name": "Walk-in", "code": "WALK", "property_id": self.property.id,
            "line_ids": [(0, 0, {"room_type_id": self.type_dlx.id})],
        })
        self.assertEqual(plan.line_ids.weekday_price, 5000)

    def test_out_of_order_requires_reason(self):
        with self.assertRaises(ValidationError):
            self.room_101.write({"is_out_of_order": True})
        with self.assertRaises(ValidationError):
            self.room_101.write({"is_out_of_order": True, "out_of_order_reason": "   "})
        self.room_101.write({"is_out_of_order": True, "out_of_order_reason": "Broken window"})
        self.assertTrue(self.room_101.is_out_of_order)

    def test_back_in_order_clears_reason(self):
        self.room_101.write({"is_out_of_order": True, "out_of_order_reason": "Broken window"})
        self.room_101.write({"is_out_of_order": False})
        self.assertFalse(self.room_101.out_of_order_reason)

    def test_check_in_time_range(self):
        with self.assertRaises(ValidationError):
            self.property.check_in_time = 24.5
