from odoo import api, fields, models

# Fields whose change must be mirrored on the auto-created room-night product.
PRODUCT_SYNC_FIELDS = {"name", "code", "base_rate", "property_id"}


class HotelRoomType(models.Model):
    _name = "hotel.room.type"
    _description = "Room Type"
    _order = "property_id, sequence, name"
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, size=10, help="Short code, unique per property, e.g. DLX.")
    description = fields.Text(translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    property_id = fields.Many2one("hotel.property", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="property_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    max_adults = fields.Integer(required=True, default=2)
    max_children = fields.Integer(required=True, default=0)
    base_rate = fields.Monetary(
        currency_field="currency_id",
        help="Rack rate per night. Pre-fills new rate plan lines.",
    )
    product_id = fields.Many2one(
        "product.product", string="Room Night Product", ondelete="restrict", copy=False,
        check_company=True,
        help="Product used to invoice room nights. Created automatically when left empty.",
    )
    product_managed = fields.Boolean(
        copy=False, readonly=True,
        help="Technical: the product was created by this room type and is kept in sync with it.",
    )
    amenity_ids = fields.Many2many("hotel.amenity", string="Amenities", check_company=True)
    room_ids = fields.One2many("hotel.room", "room_type_id")
    room_count = fields.Integer(compute="_compute_room_count")

    _code_property_uniq = models.Constraint(
        "UNIQUE(property_id, code)",
        "The room type code must be unique per property.",
    )
    _max_adults_check = models.Constraint(
        "CHECK(max_adults >= 1)",
        "A room type must allow at least one adult.",
    )
    _max_children_check = models.Constraint(
        "CHECK(max_children >= 0)",
        "The number of children cannot be negative.",
    )
    _base_rate_check = models.Constraint(
        "CHECK(base_rate >= 0)",
        "The base rate cannot be negative.",
    )

    @api.depends("room_ids")
    def _compute_room_count(self):
        for room_type in self:
            room_type.room_count = len(room_type.room_ids)

    @api.model_create_multi
    def create(self, vals_list):
        room_types = super().create(vals_list)
        for room_type in room_types.filtered(lambda rt: not rt.product_id):
            room_type.write({
                "product_id": room_type._create_room_night_product().id,
                "product_managed": True,
            })
        return room_types

    def write(self, vals):
        res = super().write(vals)
        if PRODUCT_SYNC_FIELDS & vals.keys():
            for room_type in self.filtered(lambda rt: rt.product_managed and rt.product_id):
                room_type.product_id.sudo().write(room_type._room_night_product_vals())
        return res

    def _room_night_product_vals(self):
        self.ensure_one()
        return {
            "name": self.env._("Room night - %(type)s (%(property)s)", type=self.name, property=self.property_id.code),
            "default_code": f"{self.property_id.code}-{self.code}",
            "list_price": self.base_rate,
            "company_id": self.company_id.id,
        }

    def _create_room_night_product(self):
        """Create the service product that invoices this room type's nights.

        sudo: a Hotel Manager configures room types but has no product-manager rights.
        Only the room type's company is active, so defaults that depend on the active companies
        (with account installed: the default sale tax, VAT 15%) come from that company alone.
        """
        self.ensure_one()
        vals = {
            **self._room_night_product_vals(),
            "type": "service",
            "sale_ok": True,
            "purchase_ok": False,
        }
        day = self.env.ref("uom.product_uom_day", raise_if_not_found=False)
        if day:
            vals["uom_id"] = day.id
        products = self.env["product.product"].sudo().with_context(allowed_company_ids=self.company_id.ids)
        return products.create(vals).with_env(self.env)
