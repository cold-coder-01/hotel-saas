from odoo import api, fields, models
from odoo.exceptions import UserError

from .hotel_reservation import HOLDING_STATES
from .hotel_room_occupancy import HOLD_CONTEXT, write_through_occupancy

# Statuses in which room lines may be added or removed.
LINE_EDITABLE_STATES = frozenset({"draft", "confirmed"})


class HotelReservationLine(models.Model):
    """One room of a reservation for a range of nights. The room may stay empty until check-in.
    Room, room type and dates live in hotel.room.occupancy (see there)."""

    _name = "hotel.reservation.line"
    _description = "Reservation Room"
    _inherits = {"hotel.room.occupancy": "occupancy_id"}
    _order = "reservation_id, date_from, id"
    _check_company_auto = True

    occupancy_id = fields.Many2one("hotel.room.occupancy", required=True, index=True, ondelete="cascade", readonly=True)
    reservation_id = fields.Many2one("hotel.reservation", required=True, index=True, ondelete="cascade")
    state = fields.Selection(related="reservation_id.state")
    partner_id = fields.Many2one(related="reservation_id.partner_id")
    currency_id = fields.Many2one(related="reservation_id.currency_id")
    night_ids = fields.One2many("hotel.reservation.night", "line_id", string="Nightly Prices", readonly=True)
    amount = fields.Monetary(compute="_compute_amount", currency_field="currency_id")

    @api.depends("night_ids.price")
    def _compute_amount(self):
        for line in self:
            line.amount = sum(line.night_ids.mapped("price"))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            reservation = self.env["hotel.reservation"].browse(vals.get("reservation_id"))
            if not reservation:
                continue
            if reservation.state not in LINE_EDITABLE_STATES and not (
                reservation.state == "checked_in" and self.env.context.get("hotel_room_move")
            ):
                raise UserError(self.env._("Rooms can only be added to draft or confirmed reservations."))
            vals["kind"] = "stay"
            vals["property_id"] = reservation.property_id.id
            vals.setdefault("date_from", reservation.arrival_date)
            vals.setdefault("date_to", reservation.departure_date)
            # holds_inventory follows the reservation status (see hotel.reservation._set_state).
            vals["holds_inventory"] = reservation.state in HOLDING_STATES
        lines = super(HotelReservationLine, self.with_context(**{HOLD_CONTEXT: True})).create(vals_list)
        lines = lines.with_env(self.env)
        lines.reservation_id._check_lines_within_stay()
        lines.reservation_id._check_capacity()
        if not self.env.context.get("hotel_keep_nights"):
            lines.filtered("holds_inventory")._sync_nights()
        return lines

    def write(self, vals):
        if "reservation_id" in vals and any(line.reservation_id.id != vals["reservation_id"] for line in self):
            raise UserError(self.env._("A room line can't move to another reservation."))
        if set(vals) & {"kind", "property_id", "holds_inventory"}:
            raise UserError(self.env._("These fields follow the reservation."))
        if not self.env.context.get("hotel_stay_dates"):
            locked = self.filtered(lambda line: line.state not in LINE_EDITABLE_STATES and line.state != "checked_in")
            if locked:
                raise UserError(self.env._("Reservation %(name)s can no longer be changed.", name=locked.reservation_id[:1].name))
        rest = write_through_occupancy(self, vals)
        result = super().write(rest) if rest else True
        if {"date_from", "date_to", "room_type_id"} & set(vals):
            if not self.env.context.get("hotel_stay_dates"):
                self.reservation_id._check_lines_within_stay()
            if not self.env.context.get("hotel_room_move"):
                self.reservation_id._check_capacity()
            if not self.env.context.get("hotel_keep_nights") and not self.env.context.get("hotel_stay_dates"):
                self.filtered("holds_inventory")._sync_nights()
        return result

    def unlink(self):
        if not self.env.context.get("hotel_stay_dates"):
            locked = self.filtered(lambda line: line.state not in LINE_EDITABLE_STATES)
            if locked:
                raise UserError(self.env._("Rooms of a checked-in or closed reservation can't be removed."))
            confirmed = self.reservation_id.filtered(lambda r: r.state == "confirmed")
            for reservation in confirmed:
                if not (reservation.line_ids - self):
                    raise UserError(self.env._("A confirmed reservation keeps at least one room; cancel it instead."))
        occupancies = self.occupancy_id
        result = super().unlink()
        occupancies.unlink()
        return result

    def _covers(self, day):
        self.ensure_one()
        return self.date_from <= day < self.date_to

    def _sync_nights(self):
        """Nightly prices = the line's nights. Nights that exist keep their confirmed price, missing nights
        are priced at the reservation's rate plan as it is now, nights outside the line are removed.
        sudo: prices are read-only for staff; only this method writes them."""
        Night = self.env["hotel.reservation.night"].sudo()
        to_create = []
        to_remove = Night
        for line in self:
            wanted = set(self.env["hotel.room.occupancy"]._nights_between(line.date_from, line.date_to))
            existing = line.sudo().night_ids
            to_remove |= existing.filtered(lambda night: night.date not in wanted)
            have = set(existing.mapped("date"))
            plan = line.reservation_id.rate_plan_id
            for night in sorted(wanted - have):
                to_create.append({"line_id": line.id, "date": night, "price": plan._get_night_price(line.room_type_id, night)})
        to_remove.unlink()
        Night.create(to_create)

    def _room_options(self, date_from=None):
        """Rooms of the line's type and property, each with whether it is free for the line's nights
        from `date_from` on (default: all of them), i.e. no other stay or block holds it. For the
        check-in and move dialogs (a move from a later night only needs the room from that night)."""
        self.ensure_one()
        date_from = max(date_from or self.date_from, self.date_from)
        rooms = self.env["hotel.room"].search([
            ("property_id", "=", self.property_id.id), ("room_type_id", "=", self.room_type_id.id),
        ])
        taken = self.env["hotel.room.occupancy"].sudo().search([
            ("room_id", "in", rooms.ids), ("holds_inventory", "=", True), ("id", "!=", self.occupancy_id.id),
            ("date_from", "<", self.date_to), ("date_to", ">", date_from),
        ]).room_id
        return [(room, room not in taken) for room in rooms]
