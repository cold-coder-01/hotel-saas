from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_round

LINE_KINDS = [
    ("room", "Room night"),
    ("service", "Service"),
    ("manual", "Manual"),
]
# Fields only the folio's own methods change after a line exists (staff have read access only anyway).
FROZEN_AFTER_INVOICE = frozenset({"quantity", "price_unit", "tax_ids", "folio_id", "voided", "product_id"})


class HotelFolioLine(models.Model):
    """One charge on a folio. Amounts come from the line's real account.tax records, rounded per line,
    exactly as on the invoice it becomes. Lines are never deleted: a wrong charge is voided (Manager)."""

    _name = "hotel.folio.line"
    _description = "Folio Charge"
    _order = "date, id"
    _check_company_auto = True

    folio_id = fields.Many2one("hotel.folio", required=True, index=True, ondelete="restrict", check_company=True)
    reservation_id = fields.Many2one(
        "hotel.reservation", index="btree_not_null", ondelete="restrict",
        help="The stay this charge belongs to (kept when the charge moves to a master folio).",
    )
    property_id = fields.Many2one(related="folio_id.property_id", store=True, index=True)
    company_id = fields.Many2one(related="folio_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="folio_id.currency_id")
    date = fields.Date(required=True, index=True, help="The night of a room charge, the business date of other charges.")
    kind = fields.Selection(LINE_KINDS, required=True, default="service")
    product_id = fields.Many2one("product.product", required=True, ondelete="restrict", check_company=True)
    name = fields.Char(string="Description", required=True)
    quantity = fields.Float(required=True, default=1.0, digits=(16, 2))
    price_unit = fields.Monetary(
        string="Unit Price", required=True,
        help="As entered: tax-included when the taxes are the included variants (VAT-inclusive rate plans).",
    )
    tax_ids = fields.Many2many("account.tax", string="Taxes", check_company=True)
    reservation_night_id = fields.Many2one(
        "hotel.reservation.night", string="Night", index="btree_not_null", ondelete="restrict", readonly=True,
        help="The nightly price this room charge posts. Unique: a night is never posted twice.",
    )
    source_night_id = fields.Many2one(
        "hotel.reservation.night", string="Room Night", index="btree_not_null", ondelete="restrict", readonly=True,
        help="The night a room charge is for; kept by split parts (rooms sold counts each night once).",
    )
    price_subtotal = fields.Monetary(string="Subtotal", compute="_compute_amounts", store=True)
    amount_service_charge = fields.Monetary(string="Service Charge", compute="_compute_amounts", store=True)
    amount_vat = fields.Monetary(string="VAT", compute="_compute_amounts", store=True)
    price_total = fields.Monetary(string="Total", compute="_compute_amounts", store=True)
    voided = fields.Boolean(readonly=True, copy=False, index=True)
    void_reason = fields.Char(readonly=True, copy=False)
    voided_by_id = fields.Many2one("res.users", string="Voided By", readonly=True, copy=False)
    voided_at = fields.Datetime(readonly=True, copy=False)
    transferred_from_id = fields.Many2one("hotel.folio", string="Transferred From", readonly=True, copy=False)
    split_from_id = fields.Many2one("hotel.folio.line", string="Split From", readonly=True, copy=False)
    invoice_line_id = fields.Many2one(
        "account.move.line", readonly=True, copy=False, groups="account.group_account_invoice",
    )
    invoiced = fields.Boolean(readonly=True, copy=False)

    _reservation_night_uniq = models.Constraint(
        "UNIQUE(reservation_night_id)", "A night is posted to a folio only once.",
    )
    _quantity_positive = models.Constraint("CHECK(quantity > 0)", "The quantity must be positive.")

    @api.depends("quantity", "price_unit", "tax_ids", "currency_id")
    def _compute_amounts(self):
        for line in self:
            line.update(self._amounts_for(
                line.tax_ids, line.price_unit, line.quantity,
                line.company_id or self.env.company, line.currency_id or self.env.company.currency_id,
            ))

    @api.model
    def _amounts_for(self, taxes, price_unit, quantity, company, currency):
        """Subtotal, service charge, VAT and total of `quantity` × `price_unit` with `taxes`, rounded per
        line like the invoice (the template's company rounds per line; the build check enforces it)."""
        if not taxes:
            amount = currency.round(price_unit * quantity)
            return {"price_subtotal": amount, "amount_service_charge": 0.0, "amount_vat": 0.0, "price_total": amount}
        result = taxes.sudo().compute_all(
            price_unit, currency=currency, quantity=quantity, rounding_method="round_per_line",
        )
        service_charge_ids = set(company._hotel_service_charge_taxes().ids)
        service_charge = sum(t["amount"] for t in result["taxes"] if t["id"] in service_charge_ids)
        vat = sum(t["amount"] for t in result["taxes"] if t["id"] not in service_charge_ids)
        return {
            "price_subtotal": currency.round(result["total_excluded"]),
            "amount_service_charge": currency.round(service_charge),
            "amount_vat": currency.round(vat),
            "price_total": currency.round(result["total_included"]),
        }

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        for line in lines:
            if line.folio_id.state != "open":
                raise UserError(self.env._("Folio %(folio)s is invoiced; charges can't be added.", folio=line.folio_id.name))
            if line.reservation_id and line.reservation_id.company_id != line.company_id:
                raise UserError(self.env._("The stay and the folio belong to different companies."))
        return lines

    def write(self, vals):
        if FROZEN_AFTER_INVOICE & set(vals):
            for line in self:
                if line.invoiced:
                    raise UserError(self.env._("Charge %(name)s is invoiced and can no longer change.", name=line.name))
                if line.voided:
                    raise UserError(self.env._("Charge %(name)s is voided and can no longer change.", name=line.name))
        return super().write(vals)

    def unlink(self):
        raise UserError(self.env._("Folio charges are never deleted; void them instead."))

    # --- corrections (called by hotel.folio's role-checked methods, as sudo) ---------------------

    def _void(self, reason):
        reason = (reason or "").strip()
        if not reason:
            raise UserError(self.env._("Give a reason for the void."))
        for line in self:
            if line.voided:
                raise UserError(self.env._("Charge %(name)s is already voided.", name=line.name))
            if line.invoiced or line.folio_id.state != "open":
                raise UserError(self.env._(
                    "Charge %(name)s is invoiced: correct it with a credit note in accounting.", name=line.name,
                ))
        self.write({
            "voided": True, "void_reason": reason, "voided_by_id": self.env.uid,  # sudo keeps the real user
            "voided_at": fields.Datetime.now(),
        })

    def _split(self, quantity=None, amount=None):
        """Split off part of the charge into a new line on the same folio (move it with a transfer
        afterwards). By quantity (e.g. 1 of 3 nights' laundry) or by amount (as entered, tax-included or
        not like the line). The two lines add up to the original."""
        self.ensure_one()
        if self.voided or self.invoiced or self.folio_id.state != "open":
            raise UserError(self.env._("Only open, not voided charges can be split."))
        currency = self.currency_id
        if (quantity is None) == (amount is None):
            raise UserError(self.env._("Split by quantity or by amount."))
        if quantity is not None:
            if not 0 < quantity < self.quantity:
                raise UserError(self.env._("The quantity to split off must be between 0 and %(qty)s.", qty=self.quantity))
            new_vals = {"quantity": quantity}
            self.quantity = float_round(self.quantity - quantity, precision_digits=2)
        else:
            line_amount = currency.round(self.price_unit * self.quantity)
            amount = currency.round(amount)
            if float_compare(amount, 0, precision_rounding=currency.rounding) <= 0 or \
                    float_compare(amount, line_amount, precision_rounding=currency.rounding) >= 0:
                raise UserError(self.env._("The amount to split off must be between 0 and %(amount)s.", amount=line_amount))
            new_vals = {"quantity": 1.0, "price_unit": amount}
            self.write({"quantity": 1.0, "price_unit": currency.round(line_amount - amount)})
        return self.copy({
            **new_vals, "folio_id": self.folio_id.id, "reservation_night_id": False, "source_night_id": self.source_night_id.id, "split_from_id": self.id,
            "transferred_from_id": self.transferred_from_id.id, "tax_ids": [fields.Command.set(self.tax_ids.ids)],
        })
