from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from odoo.addons.hotel_folio.models.exceptions import FolioUnsettledError

from .common import FolioCase, day


@tagged("post_install", "-at_install")
class TestSettlement(FolioCase):

    def test_deposit_is_an_open_customer_payment(self):
        reservation = self.stay(arrival=3, check_in=False)
        folio = reservation.room_folio_id
        payment = self.pay(folio, 2000.0, method="telebirr", reference="TB123")
        self.assertEqual((payment.state, payment.payment_type, payment.partner_id), ("paid", "inbound", self.guest))
        self.assertEqual(payment.journal_id.hotel_payment_method, "telebirr")
        self.assertEqual(payment.payment_reference, "TB123")
        receivable = payment.move_id.line_ids.filtered(lambda l: l.account_id.account_type == "asset_receivable")
        self.assertEqual((receivable.credit, receivable.reconciled), (2000.0, False))
        liquidity = payment.move_id.line_ids - receivable
        self.assertEqual(liquidity.account_id, payment.journal_id.default_account_id)
        self.assertEqual((folio.amount_paid, folio.balance), (2000.0, -2000.0))

    def test_reference_required_except_cash(self):
        folio = self.stay().room_folio_id
        with self.assertRaises(UserError):
            self.pay(folio, 100.0, method="card", reference="  ")
        with self.assertRaises(UserError):
            self.pay(folio, 0.0)
        with self.assertRaises(UserError):
            self.pay(folio, 100.0, method="paypal", reference="x")
        self.assertTrue(self.pay(folio, 100.0))

    def test_check_out_refused_until_paid_then_invoiced_and_reconciled(self):
        reservation = self.stay(nights=1)
        folio = reservation.room_folio_id
        self.pay(folio, 1000.0, method="cbe_birr")
        folio.with_user(self.front_desk).action_add_charge(self.minibar, 200.0)
        self.set_today(day(1))
        with self.assertRaises(FolioUnsettledError) as error:
            reservation.with_user(self.front_desk).action_check_out()
        self.assertEqual(error.exception.balance, 3000.0 + 253.0 - 1000.0)
        self.assertEqual(error.exception.folio_id, folio.id)
        self.assertEqual(reservation.state, "checked_in")
        self.assertFalse(folio.line_ids.filtered(lambda l: l.kind == "room"), "the refused check-out posted nothing")
        self.pay(folio, 2253.0, method="card")
        reservation.with_user(self.front_desk).action_check_out()
        invoice = folio.sudo().invoice_id
        self.assertEqual((reservation.state, folio.state, folio.invoice_name), ("checked_out", "invoiced", invoice.name))
        self.assertEqual(invoice.amount_total, 3253.0)
        self.assertEqual(invoice.amount_residual, 0.0)
        self.assertIn(invoice.payment_state, ("paid", "in_payment"))
        self.assertEqual(invoice.partner_id, self.guest)
        self.assertEqual(folio.balance, 0.0)

    def test_overpaid_folio_needs_a_refund_by_a_manager(self):
        reservation = self.stay(nights=1)
        folio = reservation.room_folio_id
        self.pay(folio, 3500.0)
        with self.assertRaises(FolioUnsettledError):
            reservation.with_user(self.front_desk).action_check_out()
        with self.assertRaises(AccessError):
            folio.with_user(self.front_desk).action_refund("cash", 500.0)
        with self.assertRaises(UserError):
            folio.with_user(self.manager).action_refund("cash", 9000.0)
        refund = folio.with_user(self.manager).action_refund("cash", 500.0)
        self.assertEqual(refund.payment_type, "outbound")
        self.assertEqual(folio.balance, -3000.0, "tonight is not posted yet")
        self.assertEqual(reservation._check_out_balances()[folio], 0.0)
        reservation.with_user(self.front_desk).action_check_out()
        self.assertEqual(folio.sudo().invoice_id.amount_residual, 0.0)

    def test_city_ledger_company_is_invoiced_and_owes(self):
        self.travel_co.hotel_city_ledger = True
        self.assertEqual(self.travel_co.property_account_receivable_id, self.company.hotel_city_ledger_account_id)
        self.assertEqual(self.company.hotel_city_ledger_account_id.code, "221600")
        reservation = self.stay(nights=2, plan=self.plan_corp)
        guest_folio = reservation.room_folio_id
        company_folio = self.env["hotel.folio"].with_user(self.front_desk)._hotel_create(self.travel_co, reservation=reservation)
        self.assertTrue(company_folio.city_ledger)
        reservation.with_user(self.front_desk).action_route_room_charges(company_folio)
        guest_folio.with_user(self.front_desk).action_add_charge(self.restaurant, 100.0)
        self.set_today(day(2))
        with self.assertRaises(FolioUnsettledError) as error:
            reservation.with_user(self.front_desk).action_check_out()
        self.assertEqual(error.exception.folio_id, guest_folio.id, "the guest still pays the extras")
        self.pay(guest_folio, 126.5)
        reservation.with_user(self.front_desk).action_check_out()
        invoice = company_folio.sudo().invoice_id
        self.assertEqual((invoice.partner_id, invoice.amount_total, invoice.amount_residual), (self.travel_co, 2530.0, 2530.0))
        receivable = invoice.line_ids.filtered(lambda l: l.account_id.account_type == "asset_receivable")
        self.assertEqual(receivable.account_id.code, "221600")
        self.assertEqual(company_folio.state, "invoiced")
        self.assertEqual(guest_folio.sudo().invoice_id.amount_residual, 0.0)
        self.travel_co.hotel_city_ledger = False
        self.assertNotEqual(self.travel_co.property_account_receivable_id, self.company.hotel_city_ledger_account_id)

    def test_company_without_city_ledger_pays_at_check_out(self):
        reservation = self.stay(nights=1, plan=self.plan_corp)
        company_folio = self.env["hotel.folio"].with_user(self.front_desk)._hotel_create(self.travel_co, reservation=reservation)
        reservation.with_user(self.front_desk).action_route_room_charges(company_folio)
        with self.assertRaises(FolioUnsettledError):
            reservation.with_user(self.front_desk).action_check_out()
        self.pay(company_folio, 1265.0, method="bank_transfer", reference="BT-9")
        reservation.with_user(self.front_desk).action_check_out()
        self.assertEqual(company_folio.sudo().invoice_id.amount_residual, 0.0)
        self.assertFalse(reservation.folio_ids.filtered(lambda f: f.state == "open"))

    def test_invoiced_folio_is_frozen(self):
        reservation = self.stay(nights=1)
        folio = reservation.room_folio_id
        self.pay(folio, 3000.0)
        reservation.with_user(self.front_desk).action_check_out()
        with self.assertRaises(UserError):
            folio.with_user(self.front_desk).action_add_charge(self.minibar, 10.0)
        with self.assertRaises(UserError):
            self.pay(folio, 10.0)
        with self.assertRaises(UserError):
            folio.line_ids.sudo().write({"price_unit": 1.0})
        with self.assertRaises(UserError):
            folio.line_ids.sudo().unlink()

    def test_master_folio_invoiced_by_a_manager(self):
        master = self.env["hotel.folio"].with_user(self.manager)._hotel_create(self.travel_co, property_=self.property)
        self.assertEqual(master.kind, "master")
        reservation = self.stay(nights=1)
        reservation.with_user(self.manager).action_route_room_charges(master)
        self.set_today(day(1))
        reservation._post_room_nights(day(1))
        self.assertEqual(master.amount_total, 3000.0)
        with self.assertRaises(FolioUnsettledError):
            master.with_user(self.manager).action_invoice()
        self.pay(master, 3000.0)
        with self.assertRaises(AccessError):
            master.with_user(self.front_desk).action_invoice()
        invoice = master.with_user(self.manager).action_invoice()
        self.assertEqual((invoice.amount_total, invoice.amount_residual, master.state), (3000.0, 0.0, "invoiced"))
        with self.assertRaises(UserError):
            reservation.folio_ids.with_user(self.manager).action_invoice()

    def test_invoice_pdf(self):
        reservation = self.stay(nights=1)
        folio = reservation.room_folio_id
        with self.assertRaises(UserError):
            folio.with_user(self.front_desk)._invoice_pdf()
        self.pay(folio, 3000.0)
        reservation.with_user(self.front_desk).action_check_out()
        pdf, name = folio.with_user(self.front_desk)._invoice_pdf()
        self.assertTrue(pdf, "a document is rendered (HTML in test mode)")
        self.assertEqual(name, folio.invoice_name)
        with self.assertRaises(AccessError):
            folio.with_user(self.housekeeping)._invoice_pdf()
