from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tools import SQL, float_compare, float_is_zero

from .account_journal import PAYMENT_METHODS
from .exceptions import FolioUnsettledError

FRONT_DESK = "hotel_base.group_hotel_front_desk"
MANAGER = "hotel_base.group_hotel_manager"
ACCOUNTING = "account.group_account_invoice"
FOLIO_KINDS = [
    ("stay", "Stay folio"),
    ("master", "Master folio"),
]
FOLIO_STATES = [
    ("open", "Open"),
    ("invoiced", "Invoiced"),
]
# Payments that count towards a folio (draft and cancelled ones don't).
COUNTED_PAYMENT_STATES = ("in_process", "paid")


class HotelFolio(models.Model):
    """The bill of a stay (one per reservation, created on confirmation, more for a split bill such as
    "folio B, bill to company") or of a group/company account (master folio, several stays).

    Staff (Front Desk) only read folios: every change goes through the action_* methods, which check the
    hotel role and then do the accounting writes as sudo (staff have no accounting rights)."""

    _name = "hotel.folio"
    _description = "Folio"
    _order = "id desc"
    _check_company_auto = True

    name = fields.Char(string="Number", required=True, readonly=True, copy=False, default="/", index="trigram")
    kind = fields.Selection(FOLIO_KINDS, required=True, default="stay", readonly=True)
    reservation_id = fields.Many2one(
        "hotel.reservation", index="btree_not_null", ondelete="restrict", readonly=True, check_company=True,
        help="The stay of a stay folio. Master folios collect charges of several stays.",
    )
    property_id = fields.Many2one("hotel.property", required=True, index=True, ondelete="restrict", readonly=True)
    company_id = fields.Many2one(related="property_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    partner_id = fields.Many2one(
        "res.partner", string="Bill To", required=True, index=True, ondelete="restrict", readonly=True,
        help="The guest, or the company that pays this folio.",
    )
    city_ledger = fields.Boolean(compute="_compute_city_ledger")
    state = fields.Selection(FOLIO_STATES, required=True, default="open", readonly=True, copy=False, index=True)
    line_ids = fields.One2many("hotel.folio.line", "folio_id", string="Charges", readonly=True)
    payment_ids = fields.One2many("account.payment", "hotel_folio_id", readonly=True, groups=ACCOUNTING)
    invoice_id = fields.Many2one("account.move", readonly=True, copy=False, groups=ACCOUNTING)
    invoice_name = fields.Char(readonly=True, copy=False, help="Number of the invoice, readable by hotel staff.")
    amount_untaxed = fields.Monetary(string="Subtotal", compute="_compute_amounts")
    amount_service_charge = fields.Monetary(string="Service Charge", compute="_compute_amounts")
    amount_vat = fields.Monetary(string="VAT", compute="_compute_amounts")
    amount_total = fields.Monetary(string="Total", compute="_compute_amounts")
    amount_paid = fields.Monetary(string="Paid", compute="_compute_amounts")
    balance = fields.Monetary(compute="_compute_amounts", help="Total minus payments (refunds count negative).")
    note = fields.Char()

    _stay_has_reservation = models.Constraint(
        "CHECK(kind = 'master' OR reservation_id IS NOT NULL)", "A stay folio belongs to a reservation.",
    )

    @api.depends("partner_id")
    def _compute_city_ledger(self):
        for folio in self:
            folio.city_ledger = folio.partner_id.sudo().with_company(folio.company_id).commercial_partner_id.hotel_city_ledger

    @api.depends("line_ids.price_total", "line_ids.voided")
    def _compute_amounts(self):
        paid = self._paid_amounts()
        for folio in self:
            lines = folio.line_ids.filtered(lambda line: not line.voided)
            folio.amount_untaxed = sum(lines.mapped("price_subtotal"))
            folio.amount_service_charge = sum(lines.mapped("amount_service_charge"))
            folio.amount_vat = sum(lines.mapped("amount_vat"))
            folio.amount_total = sum(lines.mapped("price_total"))
            folio.amount_paid = paid.get(folio.id, 0.0)
            folio.balance = folio.currency_id.round(folio.amount_total - folio.amount_paid)

    def _paid_amounts(self):
        """{folio id: inbound minus outbound payments} (sudo: staff can't read payments)."""
        ids = [folio_id for folio_id in self.ids if folio_id]
        if not ids:
            return {}
        groups = self.env["account.payment"].sudo()._read_group(
            [("hotel_folio_id", "in", ids), ("state", "in", COUNTED_PAYMENT_STATES)],
            ["hotel_folio_id", "payment_type"], ["amount:sum"],
        )
        paid = {}
        for folio, payment_type, amount in groups:
            paid[folio.id] = paid.get(folio.id, 0.0) + (amount if payment_type == "inbound" else -amount)
        return paid

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].next_by_code("hotel.folio") or "/"
        return super().create(vals_list)

    def unlink(self):
        raise UserError(self.env._("Folios are never deleted."))

    # --- checks ---------------------------------------------------------------------------------

    def _check_role(self, group, what):
        if not (self.env.su or self.env.user.has_group(group)):
            raise AccessError(self.env._("You are not allowed to %(what)s.", what=what))

    def _check_open(self):
        for folio in self:
            if folio.state != "open":
                raise UserError(self.env._("Folio %(name)s is invoiced and can no longer change.", name=folio.name))

    def _lock(self):
        """Serialize changes to these folios: a real row update, so a concurrent transaction that read the
        folio before this one commits fails with a serialization error and Odoo retries it."""
        if self.ids:
            self.env.cr.execute(SQL("UPDATE hotel_folio SET write_date = write_date WHERE id IN %s", tuple(self.ids)))

    # --- creating folios --------------------------------------------------------------------------

    @api.model
    def _hotel_create(self, partner, reservation=None, property_=None, note=None):
        """A stay folio for `reservation` (e.g. folio B billed to a company; Front Desk) or, without
        reservation, a master folio for a group or company (Manager)."""
        if reservation:
            self._check_role(FRONT_DESK, self.env._("open folios"))
            if reservation.state not in ("confirmed", "checked_in"):
                raise UserError(self.env._("Folios can be added to confirmed or checked-in stays only."))
            property_ = reservation.property_id
        else:
            self._check_role(MANAGER, self.env._("open master folios"))
            if not property_:
                raise UserError(self.env._("A master folio needs a property."))
        partner.check_access("read")
        return self.sudo().create({
            "kind": "stay" if reservation else "master",
            "reservation_id": reservation.id if reservation else False,
            "property_id": property_.id, "partner_id": partner.id, "note": note or False,
        }).with_env(self.env)

    # --- charges --------------------------------------------------------------------------------

    def action_add_charge(self, product, price_unit, quantity=1.0, description=None):
        """Charge a hotel service (restaurant, minibar, laundry...). Front Desk."""
        self.ensure_one()
        self._check_role(FRONT_DESK, self.env._("post charges"))
        self._check_open()
        product = product.sudo()
        if not product.hotel_service_type or product.hotel_service_type == "room":
            raise UserError(self.env._("%(product)s can't be charged to a folio here.", product=product.display_name))
        if product.company_id and product.company_id != self.company_id:
            raise UserError(self.env._("That service belongs to another company."))
        if float_compare(price_unit, 0.0, precision_rounding=self.currency_id.rounding) <= 0 or quantity <= 0:
            raise UserError(self.env._("The price and quantity must be positive."))
        taxes = self.company_id._hotel_folio_taxes(product.hotel_service_charge, product.hotel_price_included)
        return self.env["hotel.folio.line"].sudo().create({
            "folio_id": self.id,
            "reservation_id": self.reservation_id.id,
            "date": self.property_id._business_date(),
            "kind": "service",
            "product_id": product.id,
            "name": (description or "").strip() or product.name,
            "quantity": quantity,
            "price_unit": self.currency_id.round(price_unit),
            "tax_ids": [Command.set(taxes.ids)],
        }).with_env(self.env)

    def action_transfer_lines(self, lines, target):
        """Move charges to another open folio. Within the same stay: Front Desk. To a master folio or
        another stay's folio: Manager."""
        self.ensure_one()
        self._check_role(FRONT_DESK, self.env._("transfer charges"))
        if target == self:
            raise UserError(self.env._("Choose another folio."))
        if target.kind == "master" or target.reservation_id != self.reservation_id:
            self._check_role(MANAGER, self.env._("transfer charges to a master folio or another stay"))
        if target.company_id != self.company_id:
            raise UserError(self.env._("Charges can only move between folios of the same company."))
        (self | target)._check_open()
        if not lines or lines.folio_id != self:
            raise UserError(self.env._("Choose charges of folio %(name)s.", name=self.name))
        if lines.filtered("voided"):
            raise UserError(self.env._("Voided charges can't be transferred."))
        (self | target)._lock()
        lines.with_env(self.env).sudo().write({"folio_id": target.id, "transferred_from_id": self.id})
        return True

    def action_split_line(self, line, quantity=None, amount=None):
        """Split a charge in two (by quantity or amount), e.g. to move part of it to another folio. Front Desk."""
        self.ensure_one()
        self._check_role(FRONT_DESK, self.env._("split charges"))
        self._check_open()
        if line.folio_id != self:
            raise UserError(self.env._("That charge is on another folio."))
        return line.with_env(self.env).sudo()._split(quantity=quantity, amount=amount).with_env(self.env)

    def action_void_lines(self, lines, reason):
        """Cancel charges posted by mistake (they stay on the folio, struck through). Manager."""
        self.ensure_one()
        self._check_role(MANAGER, self.env._("void charges"))
        self._check_open()
        if not lines or lines.folio_id != self:
            raise UserError(self.env._("Choose charges of folio %(name)s.", name=self.name))
        lines.with_env(self.env).sudo()._void(reason)  # voided_by = this user
        return True

    # --- payments -------------------------------------------------------------------------------

    @api.model
    def _payment_journal(self, method, company):
        journal = self.env["account.journal"].sudo().search([
            ("company_id", "=", company.id), ("hotel_payment_method", "=", method),
        ], limit=1)
        if not journal:
            raise UserError(self.env._("No journal is set up for payment method %(method)s.", method=method))
        return journal

    def action_register_payment(self, method, amount, reference=None):
        """Take a payment or a deposit (Front Desk): an account.payment in the method's journal, on the
        bill-to's receivable. Reconciled with the invoice when the folio is invoiced."""
        self.ensure_one()
        self._check_role(FRONT_DESK, self.env._("take payments"))
        return self._create_payment("inbound", method, amount, reference)

    def action_refund(self, method, amount, reference=None):
        """Pay money back to the bill-to (an overpaid deposit, a cancellation). Manager."""
        self.ensure_one()
        self._check_role(MANAGER, self.env._("refund payments"))
        self._invalidate_amounts()
        if float_compare(amount, self.amount_paid, precision_rounding=self.currency_id.rounding) > 0:
            raise UserError(self.env._("A refund can't exceed what was paid (%(paid)s).", paid=self.amount_paid))
        return self._create_payment("outbound", method, amount, reference)

    def _create_payment(self, payment_type, method, amount, reference):
        self._check_open()
        if method not in dict(PAYMENT_METHODS):
            raise UserError(self.env._("Unknown payment method %(method)s.", method=method))
        amount = self.currency_id.round(amount or 0.0)
        if float_compare(amount, 0.0, precision_rounding=self.currency_id.rounding) <= 0:
            raise UserError(self.env._("The amount must be positive."))
        reference = (reference or "").strip()
        if method != "cash" and not reference:
            raise UserError(self.env._("Enter the transaction reference of the %(method)s payment.",
                                       method=dict(PAYMENT_METHODS)[method]))
        self._lock()
        journal = self._payment_journal(method, self.company_id)
        partner = self.partner_id.commercial_partner_id
        label = self.reservation_id.name if self.reservation_id else self.name
        payment = self.env["account.payment"].sudo().with_company(self.company_id).create({
            "payment_type": payment_type,
            "partner_type": "customer",
            "partner_id": partner.id,
            "amount": amount,
            "currency_id": self.currency_id.id,
            "journal_id": journal.id,
            "date": self.property_id._business_date(),
            "memo": f"{self.name} {label}" if label != self.name else self.name,
            "payment_reference": reference or False,
            "hotel_folio_id": self.id,
        })
        payment.action_post()
        self._invalidate_amounts()
        return payment

    def _payments(self):
        return self.env["account.payment"].sudo().search(
            [("hotel_folio_id", "in", self.ids), ("state", "in", COUNTED_PAYMENT_STATES)], order="date, id",
        )

    # --- invoicing --------------------------------------------------------------------------------

    def action_invoice(self):
        """Invoice a master folio (Manager). Stay folios are invoiced at check-out."""
        self._check_role(MANAGER, self.env._("invoice master folios"))
        for folio in self:
            if folio.kind != "master":
                raise UserError(self.env._("Stay folios are invoiced at check-out."))
            folio._check_settled()
        return self._invoice()

    def _check_settled(self, balances=None):
        """Raise FolioUnsettledError unless the balance is zero, or the bill-to is a city-ledger company
        (which may owe, but not be owed). `balances`: {folio: balance} to check instead of the current
        ones (check-out checks the balance after posting the remaining nights, before posting them)."""
        for folio in self:
            balance = balances[folio] if balances is not None else folio._fresh_balance()
            rounding = folio.currency_id.rounding
            amount = f"{abs(balance):,.2f} {folio.currency_id.name}"
            if float_compare(balance, 0.0, precision_rounding=rounding) < 0:
                raise FolioUnsettledError(
                    self.env._("Folio %(name)s is overpaid by %(amount)s: refund the difference first.",
                               name=folio.name, amount=amount),
                    folio=folio, balance=balance,
                )
            if not folio.city_ledger and not float_is_zero(balance, precision_rounding=rounding):
                raise FolioUnsettledError(
                    self.env._("Folio %(name)s has %(amount)s to pay.", name=folio.name, amount=amount),
                    folio=folio, balance=balance,
                )

    def _invoice(self):
        """Customer invoice per folio (one invoice line per charge), posted and reconciled with the
        folio's payments. Folios without charges are just closed. sudo: staff have no accounting rights."""
        invoices = self.env["account.move"]
        for folio in self.sudo():
            folio._check_open()
            folio._lock()
            lines = folio.line_ids.filtered(lambda line: not line.voided).sorted(lambda line: (line.date, line.id))
            if not lines:
                folio.write({"state": "invoiced"})
                continue
            day = folio.property_id._business_date()
            origin = folio.reservation_id.name if folio.reservation_id else folio.name
            invoice = self.env["account.move"].sudo().with_company(folio.company_id).create({
                "move_type": "out_invoice",
                "partner_id": folio.partner_id.id,
                "invoice_date": day,
                "date": day,
                "currency_id": folio.currency_id.id,
                "invoice_origin": f"{folio.name} {origin}" if origin != folio.name else folio.name,
                "hotel_folio_id": folio.id,
                "invoice_line_ids": [Command.create({
                    "sequence": index,
                    "product_id": line.product_id.id,
                    "name": f"{line.name} ({line.date.strftime('%d/%m/%Y')})",
                    "quantity": line.quantity,
                    "price_unit": line.price_unit,
                    "tax_ids": [Command.set(line.tax_ids.ids)],
                }) for index, line in enumerate(lines, start=1)],
            })
            invoice.action_post()
            for line, invoice_line in zip(lines, invoice.invoice_line_ids.sorted("sequence")):
                line.write({"invoice_line_id": invoice_line.id, "invoiced": True})
            folio.write({"state": "invoiced", "invoice_id": invoice.id, "invoice_name": invoice.name})
            folio._reconcile_payments(invoice)
            invoices |= invoice
        return invoices

    def _reconcile_payments(self, invoice):
        """Match the invoice's receivable with the folio's payments (deposits included), per account."""
        self.ensure_one()
        payment_lines = self._payments().move_id.line_ids
        receivables = invoice.line_ids.filtered(lambda line: line.account_id.account_type == "asset_receivable")
        for account in receivables.account_id:
            to_match = (receivables | payment_lines).filtered(
                lambda line, account=account: line.account_id == account and not line.reconciled,
            )
            if len(to_match) > 1:
                to_match.reconcile()

    def _invoice_pdf(self):
        """The invoice as PDF bytes (sudo: Front Desk prints invoices without accounting rights)."""
        self.ensure_one()
        self._check_role(FRONT_DESK, self.env._("print invoices"))
        invoice = self.sudo().invoice_id
        if not invoice:
            raise UserError(self.env._("Folio %(name)s has no invoice yet.", name=self.name))
        pdf, _type = self.env["ir.actions.report"].sudo()._render_qweb_pdf("account.account_invoices", invoice.ids)
        return pdf, invoice.name

    # --- amounts cache ---------------------------------------------------------------------------

    def _invalidate_amounts(self):
        """Payments are not a dependency of the (non-stored) amounts: drop them from the cache when a
        payment changes so the next read recomputes."""
        self.invalidate_recordset(["amount_untaxed", "amount_service_charge", "amount_vat", "amount_total",
                                   "amount_paid", "balance"])

    def _fresh_balance(self):
        self.ensure_one()
        self._invalidate_amounts()
        return self.balance
