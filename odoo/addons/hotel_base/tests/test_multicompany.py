from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HotelBaseCase


@tagged("post_install", "-at_install")
class TestMultiCompany(HotelBaseCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_b = cls.env["res.company"].create({"name": "Lake Resort PLC"})
        cls.property_b = cls.env["hotel.property"].create({
            "name": "Lake Resort", "code": "LR", "company_id": cls.company_b.id,
        })
        cls.type_b = cls.env["hotel.room.type"].create({
            "name": "Bungalow", "code": "BNG", "property_id": cls.property_b.id, "base_rate": 7000,
        })
        cls.room_b = cls.env["hotel.room"].create({
            "name": "B1", "property_id": cls.property_b.id, "room_type_id": cls.type_b.id,
        })
        cls.plan_b = cls.env["hotel.rate.plan"].create({
            "name": "BAR", "code": "BAR", "property_id": cls.property_b.id,
            "line_ids": [(0, 0, {"room_type_id": cls.type_b.id})],
        })
        cls.manager_a = cls._user("mc_manager_a", "group_hotel_manager")

    def test_children_follow_property_company(self):
        self.assertEqual(self.type_b.company_id, self.company_b)
        self.assertEqual(self.room_b.company_id, self.company_b)
        self.assertEqual(self.plan_b.line_ids.company_id, self.company_b)
        self.assertEqual(self.type_b.product_id.company_id, self.company_b)

    def test_user_does_not_see_other_company(self):
        env = self.env(user=self.manager_a)
        self.assertNotIn(self.property_b, env["hotel.property"].search([]))
        self.assertNotIn(self.room_b, env["hotel.room"].search([]))
        self.assertNotIn(self.type_b, env["hotel.room.type"].search([]))
        self.assertNotIn(self.plan_b, env["hotel.rate.plan"].search([]))
        self.assertIn(self.room_101, env["hotel.room"].search([]))
        with self.assertRaises(AccessError):
            self.room_b.with_user(self.manager_a).read(["name"])

    def test_shared_amenities_visible_everywhere(self):
        wifi = self.env.ref("hotel_base.amenity_wifi")
        self.assertFalse(wifi.company_id)
        self.assertIn(wifi, self.env(user=self.manager_a)["hotel.amenity"].search([]))
