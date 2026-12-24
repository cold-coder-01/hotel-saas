from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.addons.base.models.res_partner import _tz_get

# Python weekday() of the *night's start date*: Friday night = a stay starting on a Friday.
WEEKEND_NIGHTS = {
    "fri_sat": (4, 5),
    "sat_sun": (5, 6),
    "fri_sat_sun": (4, 5, 6),
    "none": (),
}


class HotelProperty(models.Model):
    _name = "hotel.property"
    _description = "Hotel Property"
    _inherit = ["mail.thread"]
    _order = "sequence, name"
    _check_company_auto = True

    name = fields.Char(required=True, tracking=True)
    code = fields.Char(
        required=True, size=10, tracking=True,
        help="Short code used in product codes and reports, e.g. GH.",
    )
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True, tracking=True)
    company_id = fields.Many2one(
        "res.company", required=True, index=True, tracking=True,
        default=lambda self: self.env.company,
        help="The company whose books this property posts to. Recommended: one company per property.",
    )
    currency_id = fields.Many2one(related="company_id.currency_id")
    partner_id = fields.Many2one(
        "res.partner", string="Address",
        default=lambda self: self.env.company.partner_id,
        check_company=True,
    )
    tz = fields.Selection(_tz_get, string="Timezone", required=True, default="Africa/Addis_Ababa")
    check_in_time = fields.Float(default=14.0, help="Standard check-in time (hours, local time).")
    check_out_time = fields.Float(default=12.0, help="Standard check-out time (hours, local time).")
    weekend_nights = fields.Selection(
        [
            ("fri_sat", "Friday and Saturday nights"),
            ("sat_sun", "Saturday and Sunday nights"),
            ("fri_sat_sun", "Friday, Saturday and Sunday nights"),
            ("none", "No weekend pricing"),
        ],
        required=True, default="fri_sat",
        help="Nights priced with the rate plans' weekend price.",
    )

    floor_ids = fields.One2many("hotel.floor", "property_id")
    room_type_ids = fields.One2many("hotel.room.type", "property_id")
    room_ids = fields.One2many("hotel.room", "property_id")
    # Rate plans are Front Desk and above (Housekeeping has no access to hotel.rate.plan). With groups=,
    # Odoo leaves these fields out for Housekeeping instead of raising AccessError on read.
    rate_plan_ids = fields.One2many("hotel.rate.plan", "property_id", groups="hotel_base.group_hotel_front_desk")
    # One compute per count: a shared compute would read every relation, including rate_plan_ids,
    # whenever any one count is read.
    floor_count = fields.Integer(compute="_compute_floor_count")
    room_type_count = fields.Integer(compute="_compute_room_type_count")
    room_count = fields.Integer(compute="_compute_room_count")
    rate_plan_count = fields.Integer(compute="_compute_rate_plan_count", groups="hotel_base.group_hotel_front_desk")

    _code_company_uniq = models.Constraint(
        "UNIQUE(company_id, code)",
        "The property code must be unique per company.",
    )

    @api.depends("floor_ids")
    def _compute_floor_count(self):
        for prop in self:
            prop.floor_count = len(prop.floor_ids)

    @api.depends("room_type_ids")
    def _compute_room_type_count(self):
        for prop in self:
            prop.room_type_count = len(prop.room_type_ids)

    @api.depends("room_ids")
    def _compute_room_count(self):
        for prop in self:
            prop.room_count = len(prop.room_ids)

    @api.depends("rate_plan_ids")
    def _compute_rate_plan_count(self):
        for prop in self:
            prop.rate_plan_count = len(prop.rate_plan_ids)

    @api.constrains("check_in_time", "check_out_time")
    def _check_times(self):
        for prop in self:
            for value in (prop.check_in_time, prop.check_out_time):
                if not 0 <= value < 24:
                    raise ValidationError(self.env._("Check-in and check-out times must be between 00:00 and 23:59."))

    def _is_weekend_night(self, night):
        """True if the night starting on `night` (a date) is priced as a weekend night."""
        self.ensure_one()
        return night.weekday() in WEEKEND_NIGHTS[self.weekend_nights]

    def _action_open(self, xmlid):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(xmlid)
        action["domain"] = [("property_id", "=", self.id)]
        action["context"] = {"default_property_id": self.id}
        return action

    def action_view_floors(self):
        return self._action_open("hotel_base.hotel_floor_action")

    def action_view_room_types(self):
        return self._action_open("hotel_base.hotel_room_type_action")

    def action_view_rooms(self):
        return self._action_open("hotel_base.hotel_room_action")

    def action_view_rate_plans(self):
        return self._action_open("hotel_base.hotel_rate_plan_action")
