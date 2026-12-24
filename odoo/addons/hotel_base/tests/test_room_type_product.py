from odoo.tests import tagged

from .common import HotelBaseCase


@tagged("post_install", "-at_install")
class TestRoomTypeProduct(HotelBaseCase):

    def test_product_created_automatically(self):
        product = self.type_std.product_id
        self.assertTrue(product)
        self.assertTrue(self.type_std.product_managed)
        self.assertEqual(product.type, "service")
        self.assertTrue(product.sale_ok)
        self.assertFalse(product.purchase_ok)
        self.assertEqual(product.default_code, "TH-STD")
        self.assertEqual(product.list_price, 3000)
        self.assertEqual(product.company_id, self.company)
        self.assertIn("Standard", product.name)

    def test_product_synced_on_write(self):
        self.type_std.write({"name": "Standard Queen", "code": "STQ", "base_rate": 3200})
        product = self.type_std.product_id
        self.assertIn("Standard Queen", product.name)
        self.assertEqual(product.default_code, "TH-STQ")
        self.assertEqual(product.list_price, 3200)

    def test_existing_product_kept_and_not_synced(self):
        product = self.env["product.product"].create({"name": "Generic room night", "type": "service"})
        room_type = self.env["hotel.room.type"].create({
            "name": "Suite", "code": "STE", "property_id": self.property.id, "product_id": product.id,
        })
        self.assertEqual(room_type.product_id, product)
        self.assertFalse(room_type.product_managed)
        room_type.name = "Royal Suite"
        self.assertEqual(product.name, "Generic room night")

    def test_manager_creates_room_type_without_product_rights(self):
        manager = self._user("tp_manager", "group_hotel_manager")
        room_type = self.env["hotel.room.type"].with_user(manager).create({
            "name": "Twin", "code": "TWN", "property_id": self.property.id, "base_rate": 4000,
        })
        self.assertTrue(room_type.sudo().product_id)

    def test_product_gets_company_sale_tax(self):
        # hotel_base doesn't depend on account; the template installs it.
        if "taxes_id" not in self.env["product.product"]._fields:
            self.skipTest("account is not installed")
        self.assertEqual(self.type_std.product_id.taxes_id, self.company.account_sale_tax_id)

    def test_product_taxes_only_from_its_own_company(self):
        if "taxes_id" not in self.env["product.product"]._fields:
            self.skipTest("account is not installed")
        other = self.env["res.company"].create({"name": "Lake Resort PLC"})
        other_property = self.env["hotel.property"].create({"name": "Lake Resort", "code": "LR", "company_id": other.id})
        # Both companies active, as for a user who works for several properties.
        room_type = self.env["hotel.room.type"].with_context(allowed_company_ids=[self.company.id, other.id]).create({
            "name": "Lake View", "code": "LKV", "property_id": other_property.id, "base_rate": 4000,
        })
        product = room_type.product_id
        self.assertEqual(product.company_id, other)
        self.assertFalse(product.taxes_id.filtered(lambda tax: tax.company_id != other))
