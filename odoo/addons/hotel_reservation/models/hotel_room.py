from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

# Context key for the flag/reason mirror written by _sync_out_of_order (not turned into blocks).
OUT_OF_ORDER_SYNC = "hotel_out_of_order_sync"
STAFF_GROUPS = ("hotel_base.group_hotel_front_desk", "hotel_base.group_hotel_housekeeping")


class HotelRoom(models.Model):
    """Out of order = an out-of-order block covers today (decision 33).

    is_out_of_order and out_of_order_reason stay stored fields (filters, counts, the room map), but
    they only mirror the blocks: _sync_out_of_order sets them after every block change and hourly (a
    block starting or ending at midnight). Writing them, as before, creates or ends a block, so the
    rooms API and the back office keep working unchanged."""

    _inherit = "hotel.room"

    out_of_order_until = fields.Date(
        compute="_compute_out_of_order_until",
        help="Day the current out-of-order block ends (the room is back in order on that day).",
    )

    def _current_block(self):
        self.ensure_one()
        today = self.property_id._business_date()
        return self.env["hotel.room.block"].sudo().search([
            ("room_id", "=", self.id), ("date_from", "<=", today), ("date_to", ">", today),
        ], limit=1)

    def _compute_out_of_order_until(self):
        for room in self:
            room.out_of_order_until = room._current_block().date_to if room.id else False

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.context.get(OUT_OF_ORDER_SYNC):
            return super().create(vals_list)
        requests = []
        clean_list = []
        for vals in vals_list:
            vals = dict(vals)
            requests.append((vals.pop("is_out_of_order", False), vals.pop("out_of_order_reason", False),
                             vals.pop("out_of_order_until", False)))
            clean_list.append(vals)
        rooms = super().create(clean_list)
        for room, (out_of_order, reason, until) in zip(rooms, requests):
            if out_of_order:
                room._set_out_of_order(reason, until)
        return rooms

    def write(self, vals):
        if self.env.context.get(OUT_OF_ORDER_SYNC):
            return super().write(vals)
        vals = dict(vals)
        out_of_order = vals.pop("is_out_of_order", None)
        reason_given = "out_of_order_reason" in vals
        reason = vals.pop("out_of_order_reason", None)
        until = vals.pop("out_of_order_until", None)
        result = super().write(vals) if vals else True  # hotel_base limits staff to the state fields
        if out_of_order is None and not reason_given and not until:
            return result
        if not (self.env.su or any(self.env.user.has_group(group) for group in STAFF_GROUPS)):
            raise AccessError(self.env._("Only hotel staff can mark rooms out of order."))
        for room in self:
            if out_of_order is False:
                room._end_out_of_order()
            elif out_of_order or room.is_out_of_order:
                room._set_out_of_order(reason if reason_given else None, until)
        return result

    def _set_out_of_order(self, reason=None, until=None):
        """Out of order from today until `until` (default tomorrow); updates the current block if any."""
        self.ensure_one()
        today = self.property_id._business_date()
        until = fields.Date.to_date(until) if until else None
        if until and until <= today:
            raise ValidationError(self.env._("The out-of-order period must end after today."))
        reason = (reason or "").strip() if reason is not None else None
        block = self._current_block()
        if block:
            vals = {}
            if reason is not None:
                if not reason:
                    raise ValidationError(self.env._(
                        "Room %(room)s: give a reason when marking it out of order.", room=self.name,
                    ))
                vals["reason"] = reason
            if until:
                vals["date_to"] = until
            if vals:
                block.with_env(self.env).write(vals)
            return block
        if not reason:
            raise ValidationError(self.env._("Room %(room)s: give a reason when marking it out of order.", room=self.name))
        return self.env["hotel.room.block"].create({
            "room_id": self.id, "reason": reason, "date_from": today, "date_to": until or today + timedelta(days=1),
        })

    def _end_out_of_order(self):
        """Back in order today: blocks covering today end today (or disappear if they started today)."""
        self.ensure_one()
        today = self.property_id._business_date()
        blocks = self.env["hotel.room.block"].search([
            ("room_id", "=", self.id), ("date_from", "<=", today), ("date_to", ">", today),
        ])
        blocks.filtered(lambda b: b.date_from >= today).unlink()
        blocks.filtered(lambda b: b.exists() and b.date_from < today).write({"date_to": today})
        self._sync_out_of_order()

    def _sync_out_of_order(self):
        """Mirror the blocks covering today into is_out_of_order / out_of_order_reason."""
        for room in self.sudo().with_context(**{OUT_OF_ORDER_SYNC: True}):
            block = room._current_block()
            vals = {"is_out_of_order": bool(block), "out_of_order_reason": block.reason or False}
            if (room.is_out_of_order, room.out_of_order_reason or False) != (vals["is_out_of_order"], vals["out_of_order_reason"]):
                room.write(vals)

    @api.model
    def _cron_sync_out_of_order(self):
        self.with_context(active_test=False).search([])._sync_out_of_order()

    def _occupancy_status(self):
        """{room id: "vacant" | "arriving" | "occupied" | "departing"} for each room's business date.

        For the room map, Housekeeping included: sudo, and nothing but this status leaves the method (no
        guest data). departing = checked-in guest due out today (wins over an arrival the same day)."""
        result = dict.fromkeys(self.ids, "vacant")
        rank = {"vacant": 0, "arriving": 1, "occupied": 2, "departing": 3}
        Line = self.env["hotel.reservation.line"].sudo()
        for prop in self.property_id:
            rooms = self.filtered(lambda r: r.property_id == prop)
            today = prop._business_date()
            lines = Line.search([
                ("room_id", "in", rooms.ids), ("holds_inventory", "=", True),
                ("date_from", "<=", today), ("date_to", ">=", today),
            ])
            for line in lines:
                state = line.reservation_id.state
                if state == "checked_in" and line.date_to == today:
                    status = "departing"
                elif state == "checked_in" and line.date_to > today:
                    status = "occupied"
                elif state == "confirmed" and line.date_from == today:
                    status = "arriving"
                else:
                    continue
                if rank[status] > rank[result[line.room_id.id]]:
                    result[line.room_id.id] = status
        return result
