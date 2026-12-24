from odoo import fields, models


class HotelAmenity(models.Model):
    _name = "hotel.amenity"
    _description = "Room Amenity"
    _order = "sequence, name"

    name = fields.Char(required=True, translate=True)
    icon = fields.Char(help="Optional icon name for the operations UI, e.g. wifi.")
    color = fields.Integer()
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company", index=True,
        help="Leave empty to share the amenity with every company.",
    )
