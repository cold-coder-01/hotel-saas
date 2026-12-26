from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .hotel_room_occupancy import HOLD_CONTEXT

STATES = [
    ("draft", "Draft"),
    ("confirmed", "Confirmed"),
    ("checked_in", "Checked in"),
    ("checked_out", "Checked out"),
    ("cancelled", "Cancelled"),
    ("no_show", "No-show"),
]
# Statuses in which the reservation's stays take rooms / room-type inventory (holds_inventory).
# Draft is tentative; cancelled and no-show release everything.
HOLDING_STATES = frozenset({"confirmed", "checked_in", "checked_out"})
TRANSITIONS = {
    "draft": {"confirmed", "cancelled"},
    "confirmed": {"checked_in", "cancelled", "no_show", "draft"},
    "checked_in": {"checked_out"},
    "checked_out": set(),
    "cancelled": {"draft"},
    "no_show": {"draft"},
}
SOURCES = [
    ("walk_in", "Walk-in"),
    ("phone", "Phone"),
    ("corporate", "Corporate"),
    ("website", "Website"),
    ("ota", "OTA"),
]
# Context key that allows writing `state` (only _set_state sets it).
STATE_CONTEXT = "hotel_reservation_set_state"
# Which stay dates may still change, per status.
DATE_FIELDS = {"arrival_date", "departure_date"}
EDITABLE_DATES = {"draft": DATE_FIELDS, "confirmed": DATE_FIELDS, "checked_in": {"departure_date"}}
LOCKED_STATES = frozenset({"checked_out", "cancelled", "no_show"})


class HotelReservation(models.Model):
    _name = "hotel.reservation"
    _description = "Reservation"
    _inherit = ["mail.thread"]
    _order = "arrival_date desc, id desc"
    _check_company_auto = True

    name = fields.Char(string="Number", required=True, readonly=True, copy=False, default="/", index="trigram")
    property_id = fields.Many2one("hotel.property", required=True, index=True, ondelete="restrict", tracking=True)
    company_id = fields.Many2one(related="property_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    partner_id = fields.Many2one(
        "res.partner", string="Guest", required=True, index=True, ondelete="restrict", tracking=True,
        context={"default_hotel_nationality_id": "base.et"},
    )
    agency_partner_id = fields.Many2one(
        "res.partner", string="Company / Agency", ondelete="restrict", tracking=True,
        help="Corporate client, travel agent or OTA the booking came through.",
    )
    source = fields.Selection(SOURCES, required=True, default="phone", tracking=True)
    external_ref = fields.Char(string="External Reference", help="e.g. the OTA booking number.")
    state = fields.Selection(STATES, required=True, default="draft", readonly=True, copy=False, index=True, tracking=True)
    arrival_date = fields.Date(required=True, tracking=True)
    departure_date = fields.Date(required=True, tracking=True)
    night_count = fields.Integer(string="Nights", compute="_compute_night_count", store=True)
    adults = fields.Integer(required=True, default=1, tracking=True)
    children = fields.Integer(required=True, default=0, tracking=True)
    rate_plan_id = fields.Many2one(
        "hotel.rate.plan", required=True, ondelete="restrict", tracking=True,
        domain="[('property_id', '=', property_id)]",
    )
    line_ids = fields.One2many("hotel.reservation.line", "reservation_id", string="Rooms", copy=True)
    night_ids = fields.One2many("hotel.reservation.night", "reservation_id", string="Nightly Prices", readonly=True)
    amount_total = fields.Monetary(
        compute="_compute_amount_total", currency_field="currency_id",
        help="Sum of the confirmed nightly prices (VAT as configured on the rate plan).",
    )
    room_names = fields.Char(string="Rooms Assigned", compute="_compute_room_names")
    notes = fields.Text()
    cancel_reason = fields.Char(tracking=True)
    checked_in_at = fields.Datetime(readonly=True, copy=False)
    checked_out_at = fields.Datetime(readonly=True, copy=False)

    _stay_check = models.Constraint(
        "CHECK(departure_date > arrival_date)",
        "A reservation covers at least one night: departure must be after arrival.",
    )
    _guests_check = models.Constraint(
        "CHECK(adults >= 1 AND children >= 0)",
        "A reservation needs at least one adult, and children cannot be negative.",
    )

    @api.depends("arrival_date", "departure_date")
    def _compute_night_count(self):
        for reservation in self:
            if reservation.arrival_date and reservation.departure_date:
                reservation.night_count = (reservation.departure_date - reservation.arrival_date).days
            else:
                reservation.night_count = 0

    @api.depends("night_ids.price")
    def _compute_amount_total(self):
        for reservation in self:
            reservation.amount_total = sum(reservation.night_ids.mapped("price"))

    @api.depends("line_ids.room_id")
    def _compute_room_names(self):
        for reservation in self:
            reservation.room_names = ", ".join(reservation.line_ids.room_id.mapped("name"))

    @api.constrains("property_id", "rate_plan_id")
    def _check_rate_plan_property(self):
        for reservation in self:
            if reservation.rate_plan_id.property_id != reservation.property_id:
                raise ValidationError(self.env._(
                    "Rate plan %(plan)s belongs to another property.", plan=reservation.rate_plan_id.name,
                ))

    @api.constrains("adults", "children")
    def _check_capacity(self):
        """The guests must fit in the rooms booked. Also called after room lines change."""
        for reservation in self:
            if not reservation.line_ids:
                continue
            room_types = reservation.line_ids.room_type_id
            # Rooms booked for the same night add up; the night with the least capacity counts.
            max_adults = max_children = None
            for night in self.env["hotel.room.occupancy"]._nights_between(reservation.arrival_date, reservation.departure_date):
                lines = reservation.line_ids.filtered(lambda line: line.date_from <= night < line.date_to)
                adults = sum(line.room_type_id.max_adults for line in lines)
                children = sum(line.room_type_id.max_children for line in lines)
                max_adults = adults if max_adults is None else min(max_adults, adults)
                max_children = children if max_children is None else min(max_children, children)
            if reservation.adults > (max_adults or 0) or reservation.children > (max_children or 0):
                raise ValidationError(self.env._(
                    "%(adults)s adults and %(children)s children don't fit in the rooms booked (%(types)s): at most "
                    "%(max_adults)s adults and %(max_children)s children.",
                    adults=reservation.adults, children=reservation.children,
                    types=", ".join(room_types.mapped("name")), max_adults=max_adults, max_children=max_children,
                ))

    def _check_lines_within_stay(self):
        for reservation in self:
            for line in reservation.line_ids:
                if line.date_from < reservation.arrival_date or line.date_to > reservation.departure_date:
                    raise ValidationError(self.env._(
                        "Room line %(from)s - %(to)s lies outside the stay (%(arrival)s - %(departure)s).",
                        arrival=reservation.arrival_date, departure=reservation.departure_date,
                        **{"from": line.date_from, "to": line.date_to},
                    ))

    # --- create / write -------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        if any("state" in vals and vals["state"] != "draft" for vals in vals_list):
            raise UserError(self.env._("A reservation starts as a draft; confirm it afterwards."))
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].next_by_code("hotel.reservation") or "/"
        reservations = super().create(vals_list)
        reservations._check_lines_within_stay()
        return reservations

    def write(self, vals):
        if "state" in vals and not self.env.context.get(STATE_CONTEXT):
            raise UserError(self.env._("Use the reservation's actions (confirm, check in, ...) to change its status."))
        self._check_write_allowed(vals)
        old_dates = {reservation: (reservation.arrival_date, reservation.departure_date) for reservation in self}
        result = super().write(vals)
        if DATE_FIELDS & set(vals):
            for reservation in self:
                reservation._apply_stay_dates(*old_dates[reservation])
        if DATE_FIELDS & set(vals) or "line_ids" in vals:
            self._check_lines_within_stay()
            self._check_capacity()
        return result

    def unlink(self):
        """Only reservations that never took rooms, or released them, can be deleted (history stays).
        The lines are deleted first, through their own unlink: a database cascade from reservation to
        lines would skip it and leave occupancy rows behind."""
        kept = self.filtered(lambda r: r.state not in ("draft", "cancelled", "no_show"))
        if kept:
            raise UserError(self.env._(
                "Reservation %(name)s is %(state)s: cancel it instead of deleting it.",
                name=kept[0].name, state=dict(STATES)[kept[0].state],
            ))
        self.line_ids.with_context(hotel_stay_dates=True).unlink()  # removes their occupancy rows
        return super().unlink()

    def _check_write_allowed(self, vals):
        if self.env.context.get(STATE_CONTEXT):
            return
        for reservation in self:
            if reservation.state in LOCKED_STATES and set(vals) - {"notes", "message_follower_ids"}:
                raise UserError(self.env._(
                    "Reservation %(name)s is %(state)s and can no longer be changed.",
                    name=reservation.name, state=dict(STATES)[reservation.state],
                ))
            changed_dates = {f for f in DATE_FIELDS & set(vals) if fields.Date.to_date(vals[f]) != reservation[f]}
            if changed_dates - EDITABLE_DATES.get(reservation.state, set()):
                raise UserError(self.env._(
                    "The arrival date of a checked-in reservation can't change.",
                ))
            if reservation.state == "checked_in" and "departure_date" in changed_dates:
                departure = fields.Date.to_date(vals["departure_date"])
                if departure < reservation.property_id._business_date():
                    raise UserError(self.env._("The departure date can't be in the past."))
            if reservation.state in HOLDING_STATES and "rate_plan_id" in vals and vals["rate_plan_id"] != reservation.rate_plan_id.id:
                raise UserError(self.env._(
                    "Confirmed prices follow the rate plan chosen at confirmation. To change the rate plan, "
                    "reset the reservation to draft first.",
                ))
            if "property_id" in vals and vals["property_id"] != reservation.property_id.id and reservation.line_ids:
                raise UserError(self.env._("Remove the rooms before moving a reservation to another property."))

    def _apply_stay_dates(self, old_arrival, old_departure):
        """Follow a change of arrival/departure with the room lines: lines that started on the old arrival
        start on the new one, lines that ended on the old departure end on the new one, everything is
        clipped to the new stay and lines left without a night are removed. Confirmed prices of the
        nights that stay are kept; added nights are priced at the current rate (_sync_nights)."""
        self.ensure_one()
        arrival, departure = self.arrival_date, self.departure_date
        if (arrival, departure) == (old_arrival, old_departure):
            return
        to_remove = self.env["hotel.reservation.line"]
        # Shrink first, then grow: lines never need more inventory than the final result.
        changes = []
        for line in self.line_ids:
            date_from = arrival if line.date_from == old_arrival else line.date_from
            date_to = departure if line.date_to == old_departure else line.date_to
            date_from, date_to = max(date_from, arrival), min(date_to, departure)
            if date_from >= date_to:
                to_remove |= line
            elif (date_from, date_to) != (line.date_from, line.date_to):
                changes.append((line, date_from, date_to))
        if to_remove:
            to_remove.with_context(hotel_stay_dates=True).unlink()
        shrinking = [c for c in changes if c[1] >= c[0].date_from and c[2] <= c[0].date_to]
        for line, date_from, date_to in shrinking + [c for c in changes if c not in shrinking]:
            line.with_context(hotel_stay_dates=True).write({"date_from": date_from, "date_to": date_to})
        if self.state in HOLDING_STATES:
            self.line_ids._sync_nights()

    # --- status: the only way to change state and holds_inventory ----------------------------

    def _set_state(self, new_state, **vals):
        """Change the status and, with it, whether the stays hold inventory. Every status change goes
        through here, so holds_inventory can never drift from the status."""
        for reservation in self:
            if new_state not in TRANSITIONS[reservation.state]:
                raise UserError(self.env._(
                    "Reservation %(name)s can't go from %(old)s to %(new)s.",
                    name=reservation.name, old=dict(STATES)[reservation.state], new=dict(STATES)[new_state],
                ))
        self.with_context(**{STATE_CONTEXT: True}).write({"state": new_state, **vals})
        holds = new_state in HOLDING_STATES
        lines = self.line_ids
        to_change = lines.filtered(lambda line: line.holds_inventory != holds)
        to_change.occupancy_id.with_context(**{HOLD_CONTEXT: True}).write({"holds_inventory": holds})
        if holds:
            lines._sync_nights()
        else:
            lines.sudo().night_ids.unlink()

    def action_confirm(self):
        for reservation in self:
            if not reservation.line_ids:
                raise UserError(self.env._("Add at least one room before confirming %(name)s.", name=reservation.name))
        self._set_state("confirmed")
        return True

    def action_cancel(self, reason=None):
        self._set_state("cancelled", **({"cancel_reason": reason} if reason else {}))
        return True

    def action_no_show(self):
        for reservation in self:
            if reservation.property_id._business_date() < reservation.arrival_date:
                raise UserError(self.env._(
                    "%(name)s can be marked as a no-show from its arrival date (%(date)s).",
                    name=reservation.name, date=reservation.arrival_date,
                ))
        self._set_state("no_show")
        return True

    def action_reset_to_draft(self):
        self._set_state("draft", cancel_reason=False)
        return True

    def action_check_in(self, rooms=None):
        """Check the guest in. `rooms`: {reservation.line: hotel.room} assignments to make first. Every
        room line covering today needs a clean or inspected room; the guest's registration (nationality,
        ID type and number) must be complete."""
        self.ensure_one()
        if self.state != "confirmed":
            raise UserError(self.env._("Only a confirmed reservation can be checked in."))
        today = self.property_id._business_date()
        if not self.arrival_date <= today < self.departure_date:
            raise UserError(self.env._(
                "%(name)s can be checked in from its arrival date (%(arrival)s) until the day before departure "
                "(%(departure)s); today is %(today)s.",
                name=self.name, arrival=self.arrival_date, departure=self.departure_date, today=today,
            ))
        missing = self.partner_id._hotel_registration_missing()
        if missing:
            raise UserError(self.env._(
                "Complete the guest registration before check-in: %(missing)s.", missing=", ".join(missing),
            ))
        for line, room in (rooms or {}).items():
            if line.reservation_id != self:
                raise UserError(self.env._("Room line %(line)s belongs to another reservation.", line=line.id))
            if line.room_id != room:
                line.write({"room_id": room.id})
        current = self.line_ids.filtered(lambda line: line._covers(today))
        if not current:
            raise UserError(self.env._("No room of %(name)s covers tonight.", name=self.name))
        for line in current:
            room = line.room_id
            if not room:
                raise UserError(self.env._("Assign a room to every %(type)s line before check-in.", type=line.room_type_id.name))
            if room.is_out_of_order:
                raise UserError(self.env._("Room %(room)s is out of order.", room=room.name))
            if room.housekeeping_state not in ("clean", "inspected"):
                raise UserError(self.env._(
                    "Room %(room)s is %(state)s; a guest can only check in to a clean or inspected room.",
                    room=room.name, state=dict(room._fields["housekeeping_state"].selection)[room.housekeeping_state].lower(),
                ))
        self._set_state("checked_in", checked_in_at=fields.Datetime.now())
        return True

    def action_check_out(self):
        """Check the guest out. Leaving before the planned departure frees the remaining nights (at least
        one night stays charged); the rooms become dirty."""
        self.ensure_one()
        if self.state != "checked_in":
            raise UserError(self.env._("Only a checked-in reservation can be checked out."))
        today = self.property_id._business_date()
        if today < self.departure_date:
            self.write({"departure_date": max(today, self.arrival_date + timedelta(days=1))})
        rooms = self.line_ids.filtered(lambda line: line.date_to == self.departure_date).room_id
        # sudo: staff may write room state fields anyway, but check-out is trusted code (hotel_base).
        rooms.sudo().write({"housekeeping_state": "dirty"})
        self._set_state("checked_out", checked_out_at=fields.Datetime.now())
        return True

    def action_move_room(self, line, room, day):
        """Move the stay of `line` to `room` from the night of `day` on. Before the line's first night
        this just changes the room; later, the line is split so past nights keep their room. Confirmed
        prices move with the nights."""
        self.ensure_one()
        if line.reservation_id != self:
            raise UserError(self.env._("That room line belongs to another reservation."))
        if self.state in LOCKED_STATES:
            raise UserError(self.env._("Reservation %(name)s can no longer be changed.", name=self.name))
        if not line.date_from <= day < line.date_to:
            raise UserError(self.env._(
                "The move date must be one of the line's nights (%(from)s - %(to)s).",
                **{"from": line.date_from, "to": line.date_to - timedelta(days=1)},
            ))
        today = self.property_id._business_date()
        if self.state == "checked_in" and day < today:
            raise UserError(self.env._("Past nights can't be moved."))
        if self.state == "checked_in" and line._covers(today) and room.housekeeping_state not in ("clean", "inspected"):
            raise UserError(self.env._("Room %(room)s is not clean yet.", room=room.name))
        old_room, date_to = line.room_id, line.date_to
        guest_leaves_old_room = self.state == "checked_in" and day == today and old_room and old_room != room
        if day == line.date_from:
            line.write({"room_id": room.id, "room_type_id": room.room_type_id.id})
            if guest_leaves_old_room:
                old_room.sudo().write({"housekeeping_state": "dirty"})
            return line
        nights = line.sudo().night_ids.filtered(lambda night: night.date >= day)
        # The old line shrinks before the new one exists: capacity is checked once both are in place.
        line.with_context(hotel_keep_nights=True, hotel_room_move=True).write({"date_to": day})
        new_line = self.env["hotel.reservation.line"].with_context(hotel_keep_nights=True, hotel_room_move=True).create({
            "reservation_id": self.id, "room_type_id": room.room_type_id.id, "room_id": room.id,
            "date_from": day, "date_to": date_to,
        })
        nights.write({"line_id": new_line.id})
        new_line._sync_nights()
        self._check_capacity()
        if guest_leaves_old_room:
            old_room.sudo().write({"housekeeping_state": "dirty"})
        return new_line

    # --- read helpers for the API ---------------------------------------------------------------

    def _quote(self):
        """Total at the rate plan's current prices (drafts have no fixed prices yet); None if some
        night can't be priced (no price for a room type, plan not valid that night)."""
        self.ensure_one()
        total = 0.0
        for line in self.line_ids:
            for night in self.env["hotel.room.occupancy"]._nights_between(line.date_from, line.date_to):
                try:
                    total += self.rate_plan_id._get_night_price(line.room_type_id, night)
                except UserError:
                    return None
        return total

    def _allowed_actions(self):
        """The actions the UI may offer now (the methods re-check everything)."""
        self.ensure_one()
        today = self.property_id._business_date()
        actions = []
        if self.state == "draft":
            actions.append("confirm")
        if self.state in ("draft", "confirmed"):
            actions.append("cancel")
        if self.state == "confirmed" and today >= self.arrival_date:
            actions.append("no_show")
        if self.state == "confirmed" and self.arrival_date <= today < self.departure_date:
            actions.append("check_in")
        if self.state == "checked_in":
            actions.append("check_out")
        if self.state in ("confirmed", "checked_in"):
            actions.append("move_room")
        if self.state in ("confirmed", "cancelled", "no_show"):
            actions.append("reset_to_draft")
        return actions
