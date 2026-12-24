from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class HotelRatePlan(models.Model):
    """A named set of prices (BAR, Corporate, ...) with one line per room type.

    Seasons will later be added as dated lines; reservations point at the plan.
    """

    _name = "hotel.rate.plan"
    _description = "Rate Plan"
    _order = "property_id, sequence, name"
    _check_company_auto = True

    name = fields.Char(required=True)
    code = fields.Char(required=True, size=20, help="Short code, unique per property, e.g. BAR.")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    property_id = fields.Many2one("hotel.property", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="property_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    vat_included = fields.Boolean(
        string="Prices Include VAT", default=True,
        help="If set, the prices below already include VAT; the folio extracts it when posting.",
    )
    date_from = fields.Date(string="Valid From")
    date_to = fields.Date(string="Valid To")
    line_ids = fields.One2many("hotel.rate.plan.line", "rate_plan_id", string="Prices", copy=True)
    note = fields.Text()

    _code_property_uniq = models.Constraint(
        "UNIQUE(property_id, code)",
        "The rate plan code must be unique per property.",
    )
    _dates_check = models.Constraint(
        "CHECK(date_from IS NULL OR date_to IS NULL OR date_to >= date_from)",
        "The end of validity must be on or after its start.",
    )

    def _is_valid_on(self, night):
        self.ensure_one()
        return (not self.date_from or self.date_from <= night) and (not self.date_to or night <= self.date_to)

    def _get_night_price(self, room_type, night):
        """Price of one night starting on `night` (a date) for `room_type`.

        Returns the amount as configured (VAT included or not, see `vat_included`).
        Raises UserError when the plan cannot price that night.
        """
        self.ensure_one()
        if not self.active:
            raise UserError(self.env._("Rate plan %(plan)s is archived.", plan=self.name))
        if not self._is_valid_on(night):
            raise UserError(self.env._(
                "Rate plan %(plan)s is not valid on %(date)s.", plan=self.name, date=night,
            ))
        line = self.line_ids.filtered(lambda l: l.room_type_id == room_type)
        if not line:
            raise UserError(self.env._(
                "Rate plan %(plan)s has no price for room type %(type)s.",
                plan=self.name, type=room_type.name,
            ))
        return line._price_for(night)


class HotelRatePlanLine(models.Model):
    _name = "hotel.rate.plan.line"
    _description = "Rate Plan Price"
    _order = "rate_plan_id, room_type_id"
    _check_company_auto = True

    rate_plan_id = fields.Many2one("hotel.rate.plan", required=True, index=True, ondelete="cascade")
    property_id = fields.Many2one(related="rate_plan_id.property_id", store=True)
    company_id = fields.Many2one(related="rate_plan_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="rate_plan_id.currency_id")
    room_type_id = fields.Many2one(
        "hotel.room.type", required=True, index=True, ondelete="restrict",
        domain="[('property_id', '=', property_id)]",
    )
    weekday_price = fields.Monetary(
        currency_field="currency_id",
        compute="_compute_weekday_price", store=True, readonly=False, precompute=True,
    )
    weekend_price = fields.Monetary(
        currency_field="currency_id",
        help="Leave at 0 to use the weekday price on weekend nights too.",
    )

    _room_type_uniq = models.Constraint(
        "UNIQUE(rate_plan_id, room_type_id)",
        "A rate plan can have only one price line per room type.",
    )
    _prices_check = models.Constraint(
        "CHECK(weekday_price >= 0 AND weekend_price >= 0)",
        "Prices cannot be negative.",
    )

    @api.depends("room_type_id")
    def _compute_weekday_price(self):
        for line in self:
            if not line.weekday_price:
                line.weekday_price = line.room_type_id.base_rate

    @api.constrains("rate_plan_id", "room_type_id")
    def _check_same_property(self):
        for line in self:
            if line.room_type_id.property_id != line.rate_plan_id.property_id:
                raise ValidationError(self.env._(
                    "Room type %(type)s belongs to another property than rate plan %(plan)s.",
                    type=line.room_type_id.name, plan=line.rate_plan_id.name,
                ))

    def _price_for(self, night):
        self.ensure_one()
        if self.weekend_price and self.rate_plan_id.property_id._is_weekend_night(night):
            return self.weekend_price
        return self.weekday_price
