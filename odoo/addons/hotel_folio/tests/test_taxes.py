from odoo.tests import tagged

from .common import FolioCase, day


@tagged("post_install", "-at_install")
class TestFolioTaxes(FolioCase):
    """Service charge 10% first, VAT 15% on price + service charge, real account.tax records, rounded
    per line (decision 46)."""

    def charge(self, folio, product, price, quantity=1.0):
        return folio.with_user(self.front_desk).action_add_charge(product, price, quantity)

    def test_setup_is_idempotent(self):
        company = self.company
        before = (company.hotel_service_charge_tax_id, company.hotel_vat_incl_tax_id,
                  self.env["account.journal"].search_count([("company_id", "=", company.id), ("hotel_payment_method", "!=", False)]))
        company._hotel_folio_setup()
        after = (company.hotel_service_charge_tax_id, company.hotel_vat_incl_tax_id,
                 self.env["account.journal"].search_count([("company_id", "=", company.id), ("hotel_payment_method", "!=", False)]))
        self.assertEqual(before, after)
        self.assertEqual(after[2], 5)
        self.assertEqual(company.hotel_service_charge_tax_id.tax_exigibility, "on_invoice")
        self.assertTrue(company.hotel_service_charge_tax_id.include_base_amount)
        self.assertEqual(company.hotel_service_charge_incl_tax_id.price_include_override, "tax_included")
        self.assertEqual(company.hotel_vat_incl_tax_id.price_include_override, "tax_included")
        self.assertEqual(company.hotel_vat_incl_tax_id.amount, company.account_sale_tax_id.amount)
        self.assertEqual(self.laundry.hotel_service_charge, False)
        self.assertTrue(self.minibar.hotel_service_charge and self.restaurant.hotel_service_charge)

    def test_inclusive_rate_contains_service_charge_and_vat(self):
        """1,265 on a VAT-inclusive plan = 1,000 + 100 service charge + 165 VAT."""
        reservation = self.stay(nights=1, check_in=False)
        line = self.env["hotel.folio.line"].create({
            **reservation._room_charge_vals(reservation.night_ids, reservation.room_folio_id), "price_unit": 1265.0,
        })
        self.assertAmounts(line, 1000.0, 100.0, 165.0, 1265.0)

    def test_exclusive_rate_adds_service_charge_then_vat(self):
        reservation = self.stay(nights=1, plan=self.plan_corp)
        self.set_today(day(1))
        reservation._post_room_nights(reservation.departure_date)
        self.assertAmounts(reservation.room_folio_id.line_ids, 1000.0, 100.0, 165.0, 1265.0)

    def test_laundry_has_no_service_charge(self):
        folio = self.folio(self.stay())
        self.assertAmounts(self.charge(folio, self.laundry, 200.0), 200.0, 0.0, 30.0, 230.0)
        self.assertAmounts(self.charge(folio, self.minibar, 200.0), 200.0, 20.0, 33.0, 253.0)

    def test_rounding_per_line(self):
        folio = self.folio(self.stay())
        # 333.33 + 33.33 service charge = 366.66; VAT 54.999 -> 55.00
        self.assertAmounts(self.charge(folio, self.restaurant, 333.33), 333.33, 33.33, 55.0, 421.66)
        # three lines of 0.10: each line rounds on its own (service charge 0.01, VAT 0.02)
        line = self.charge(folio, self.restaurant, 0.10, quantity=3)
        self.assertAmounts(line, 0.30, 0.03, 0.05, 0.38)

    def test_inclusive_bar_night_splits_exactly(self):
        reservation = self.stay(nights=1)
        self.set_today(day(1))
        reservation._post_room_nights(reservation.departure_date)
        line = reservation.room_folio_id.line_ids
        self.assertEqual(line.price_total, 3000.0)
        self.assertAlmostEqual(line.price_subtotal + line.amount_service_charge + line.amount_vat, 3000.0, places=2)
        # Odoo extracts included taxes last-first: VAT 391.30 of 3000, then service charge 237.15 of 2608.70
        self.assertAmounts(line, 2371.55, 237.15, 391.30, 3000.0)
        self.assertEqual(line.tax_ids, self.company.hotel_service_charge_incl_tax_id | self.company.hotel_vat_incl_tax_id)

    def test_invoice_matches_folio_line_by_line(self):
        reservation = self.stay(nights=2)
        folio = self.folio(reservation)
        for product, price, qty in [(self.restaurant, 333.33, 1), (self.minibar, 87.5, 3), (self.laundry, 45.55, 2),
                                    (self.restaurant, 0.10, 3)]:
            self.charge(folio, product, price, qty)
        self.set_today(day(2))
        reservation._post_room_nights(reservation.departure_date)
        self.pay(folio, folio.balance)
        reservation.with_user(self.front_desk).action_check_out()
        invoice = folio.sudo().invoice_id
        self.assertEqual(invoice.state, "posted")
        self.assertEqual(invoice.amount_total, folio.amount_total)
        self.assertEqual(invoice.amount_untaxed, folio.amount_untaxed)
        self.assertEqual(invoice.amount_tax, folio.amount_service_charge + folio.amount_vat)
        for line in folio.line_ids:
            self.assertEqual(line.sudo().invoice_line_id.price_total, line.price_total)
            self.assertEqual(line.sudo().invoice_line_id.price_subtotal, line.price_subtotal)
        service_charge = invoice.line_ids.filtered(lambda l: l.tax_line_id == self.company.hotel_service_charge_incl_tax_id
                                                   or l.tax_line_id == self.company.hotel_service_charge_tax_id)
        self.assertEqual(-sum(service_charge.mapped("balance")), folio.amount_service_charge)
        self.assertEqual(service_charge.account_id.code, "305500")
        self.assertEqual(service_charge.account_id.account_type, "liability_current")
        room_income = invoice.invoice_line_ids.filtered(lambda l: l.product_id == self.type_std.product_id).account_id
        self.assertEqual(room_income.code, "110100")

    def test_taxes_of_a_charge_follow_the_product(self):
        folio = self.folio(self.stay())
        self.minibar.product_tmpl_id.hotel_price_included = True
        line = self.charge(folio, self.minibar, 1265.0)
        self.assertAmounts(line, 1000.0, 100.0, 165.0, 1265.0)
        self.assertEqual(line.tax_ids, self.company.hotel_service_charge_incl_tax_id | self.company.hotel_vat_incl_tax_id)
