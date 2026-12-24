from odoo import api, fields, models


class HotelFloor(models.Model):
    _name = "hotel.floor"
    _description = "Hotel Floor"
    _order = "property_id, sequence, name"

    name = fields.Char(required=True)
    sequence = fields.Integer(string="Level", default=1)
    active = fields.Boolean(default=True)
    property_id = fields.Many2one("hotel.property", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="property_id.company_id", store=True, index=True)
    room_ids = fields.One2many("hotel.room", "floor_id")
    room_count = fields.Integer(compute="_compute_room_count")

    _name_property_uniq = models.Constraint(
        "UNIQUE(property_id, name)",
        "The floor name must be unique per property.",
    )

    @api.depends("room_ids")
    def _compute_room_count(self):
        for floor in self:
            floor.room_count = len(floor.room_ids)
