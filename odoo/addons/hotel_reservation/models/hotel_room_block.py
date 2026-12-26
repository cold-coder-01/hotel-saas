from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .hotel_room_occupancy import HOLD_CONTEXT, write_through_occupancy


class HotelRoomBlock(models.Model):
    """A room out of order for a range of dates. It takes the room in the same exclusion constraint
    as stays (hotel.room.occupancy), so a block and a stay can never overlap."""

    _name = "hotel.room.block"
    _description = "Out-of-Order Block"
    _inherits = {"hotel.room.occupancy": "occupancy_id"}
    _order = "date_from desc, id desc"
    _check_company_auto = True

    occupancy_id = fields.Many2one("hotel.room.occupancy", required=True, index=True, ondelete="cascade", readonly=True)
    reason = fields.Char(required=True)

    @api.constrains("reason")
    def _check_reason(self):
        for block in self:
            if not (block.reason or "").strip():
                raise ValidationError(self.env._("Give a reason for the out-of-order block."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            room = self.env["hotel.room"].browse(vals.get("room_id"))
            if not room:
                raise ValidationError(self.env._("An out-of-order block needs a room."))
            vals.update(kind="block", property_id=room.property_id.id, room_type_id=room.room_type_id.id, holds_inventory=True)
            if "reason" in vals:
                vals["reason"] = (vals["reason"] or "").strip()
        blocks = super(HotelRoomBlock, self.with_context(**{HOLD_CONTEXT: True})).create(vals_list).with_env(self.env)
        blocks.room_id._sync_out_of_order()
        return blocks

    def write(self, vals):
        if set(vals) & {"room_id", "room_type_id", "property_id", "kind", "holds_inventory"}:
            raise ValidationError(self.env._("A block can't move to another room; end it and create a new one."))
        if "reason" in vals:
            vals = {**vals, "reason": (vals["reason"] or "").strip()}
        rest = write_through_occupancy(self, vals)
        result = super().write(rest) if rest else True
        self.room_id._sync_out_of_order()
        return result

    def unlink(self):
        rooms, occupancies = self.room_id, self.occupancy_id
        result = super().unlink()
        occupancies.unlink()
        rooms._sync_out_of_order()
        return result
