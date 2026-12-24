from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

# The only fields Front Desk and Housekeeping may change on a room.
ROOM_STAFF_FIELDS = frozenset({"housekeeping_state", "is_out_of_order", "out_of_order_reason"})


class HotelRoom(models.Model):
    _name = "hotel.room"
    _description = "Hotel Room"
    _inherit = ["mail.thread"]
    _order = "property_id, sequence, name"
    _check_company_auto = True

    name = fields.Char(string="Room Number", required=True, tracking=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True, tracking=True)
    property_id = fields.Many2one("hotel.property", required=True, index=True, ondelete="restrict", tracking=True)
    company_id = fields.Many2one(related="property_id.company_id", store=True, index=True)
    floor_id = fields.Many2one(
        "hotel.floor", index=True, ondelete="restrict",
        domain="[('property_id', '=', property_id)]",
        help="Optional: lodges and bungalows have no floors.",
    )
    room_type_id = fields.Many2one(
        "hotel.room.type", required=True, index=True, ondelete="restrict", tracking=True,
        domain="[('property_id', '=', property_id)]",
    )
    housekeeping_state = fields.Selection(
        [("dirty", "Dirty"), ("clean", "Clean"), ("inspected", "Inspected")],
        required=True, default="clean", tracking=True,
    )
    is_out_of_order = fields.Boolean(string="Out of Order", tracking=True)
    out_of_order_reason = fields.Char(tracking=True)
    max_adults = fields.Integer(related="room_type_id.max_adults")
    max_children = fields.Integer(related="room_type_id.max_children")
    notes = fields.Text()

    # A plain UNIQUE index ignores `active`, so an archived "101" still blocks a new "101".
    _name_property_uniq = models.Constraint(
        "UNIQUE(property_id, name)",
        "The room number must be unique per property (archived rooms included).",
    )

    @api.constrains("property_id", "floor_id", "room_type_id")
    def _check_same_property(self):
        for room in self:
            if room.floor_id and room.floor_id.property_id != room.property_id:
                raise ValidationError(self.env._(
                    "Room %(room)s: floor %(floor)s belongs to another property.",
                    room=room.name, floor=room.floor_id.name,
                ))
            if room.room_type_id.property_id != room.property_id:
                raise ValidationError(self.env._(
                    "Room %(room)s: room type %(type)s belongs to another property.",
                    room=room.name, type=room.room_type_id.name,
                ))

    @api.constrains("is_out_of_order", "out_of_order_reason")
    def _check_out_of_order_reason(self):
        for room in self:
            if room.is_out_of_order and not (room.out_of_order_reason or "").strip():
                raise ValidationError(self.env._(
                    "Room %(room)s: give a reason when marking it out of order.", room=room.name,
                ))

    @api.onchange("property_id")
    def _onchange_property_id(self):
        if self.floor_id.property_id != self.property_id:
            self.floor_id = False
        if self.room_type_id.property_id != self.property_id:
            self.room_type_id = False

    @api.onchange("is_out_of_order")
    def _onchange_is_out_of_order(self):
        if not self.is_out_of_order:
            self.out_of_order_reason = False

    def write(self, vals):
        # Front Desk and Housekeeping may only change the room's state. Trusted code
        # (sudo, e.g. check-out marking a room dirty) and managers are not restricted.
        if not self.env.su and not self.env.user.has_group("hotel_base.group_hotel_manager"):
            forbidden = set(vals) - ROOM_STAFF_FIELDS
            if forbidden:
                raise AccessError(self.env._(
                    "You can only change the housekeeping and out-of-order status of a room. "
                    "Ask a Hotel Manager to change: %(fields)s",
                    fields=", ".join(sorted(forbidden)),
                ))
        if "is_out_of_order" in vals and not vals["is_out_of_order"]:
            vals = {**vals, "out_of_order_reason": False}
        return super().write(vals)

    def action_set_dirty(self):
        self.write({"housekeeping_state": "dirty"})

    def action_set_clean(self):
        self.write({"housekeeping_state": "clean"})

    def action_set_inspected(self):
        self.write({"housekeeping_state": "inspected"})
