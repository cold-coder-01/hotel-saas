from odoo import fields, models
from odoo.tools import SQL


class HotelRoomType(models.Model):
    _inherit = "hotel.room.type"

    # Technical: bumped by every change that takes or frees inventory of this type (see
    # _lock_inventory). Never shown or read.
    inventory_seq = fields.Integer(default=0, readonly=True, copy=False)

    def _lock_inventory(self):
        """Serialize inventory changes per room type.

        Locks the rows in id order (no deadlocks between two bookings of the same types), then
        updates them. Odoo runs transactions in REPEATABLE READ: a plain row lock would let a second
        booking wait and then count with its old snapshot, missing the first booking. Updating the
        row makes the second transaction fail with a serialization error instead, and Odoo retries
        the whole request with a fresh snapshot, which then sees the first booking.
        """
        if not self:
            return
        ids = tuple(sorted(set(self.ids)))
        self.env.cr.execute(SQL(
            "SELECT id FROM hotel_room_type WHERE id IN %s ORDER BY id FOR NO KEY UPDATE", ids,
        ))
        self.env.cr.execute(SQL(
            "UPDATE hotel_room_type SET inventory_seq = COALESCE(inventory_seq, 0) + 1 WHERE id IN %s", ids,
        ))
        self.invalidate_recordset(["inventory_seq"])
