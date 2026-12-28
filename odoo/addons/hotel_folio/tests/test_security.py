from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import FolioCase


@tagged("post_install", "-at_install")
class TestFolioSecurity(FolioCase):

    def setUp(self):
        super().setUp()
        self.reservation = self.stay(nights=1)
        self.folio_rec = self.reservation.room_folio_id

    def test_housekeeping_sees_no_folio(self):
        Folio = self.env["hotel.folio"].with_user(self.housekeeping)
        with self.assertRaises(AccessError):
            Folio.search([])
        with self.assertRaises(AccessError):
            self.env["hotel.folio.line"].with_user(self.housekeeping).search([])
        with self.assertRaises(AccessError):
            self.folio_rec.with_user(self.housekeeping).action_add_charge(self.minibar, 10.0)
        with self.assertRaises(AccessError):
            self.pay(self.folio_rec, 10.0, user=self.housekeeping)

    def test_front_desk_reads_but_only_changes_through_actions(self):
        folio = self.folio_rec.with_user(self.front_desk)
        self.assertEqual(folio.partner_id, self.guest)
        with self.assertRaises(AccessError):
            folio.write({"partner_id": self.travel_co.id})
        with self.assertRaises(AccessError):
            self.env["hotel.folio.line"].with_user(self.front_desk).create({
                "folio_id": folio.id, "product_id": self.minibar.id, "name": "x", "price_unit": 1.0, "date": "2027-01-04",
            })
        with self.assertRaises(AccessError):
            folio.payment_ids  # accounting field
        self.pay(self.folio_rec, 100.0)
        self.assertEqual(folio.amount_paid, 100.0, "staff see what was paid without accounting rights")

    def test_front_desk_has_no_accounting_rights(self):
        self.pay(self.folio_rec, 100.0)
        with self.assertRaises(AccessError):
            self.env["account.payment"].with_user(self.front_desk).search([])
        with self.assertRaises(AccessError):
            self.env["account.move"].with_user(self.front_desk).search([])

    def test_other_company_folios_are_invisible(self):
        other_company = self.env["res.company"].create({"name": "Other Hotel PLC"})
        outsider = self._user("res_outsider_fd", "group_hotel_front_desk", company=other_company)
        self.assertFalse(self.env["hotel.folio"].with_user(outsider).search([]))
