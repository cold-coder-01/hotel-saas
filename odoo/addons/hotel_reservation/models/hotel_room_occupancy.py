"""One table for everything that takes a room or room-type inventory: reservation lines (stays) and
out-of-order blocks. Both models delegate to it (_inherits), so the ORM writes their room and dates
into this table and PostgreSQL protects it:

- a room can never be taken twice for the same night: EXCLUDE constraint, enforced by PostgreSQL
  for concurrent transactions too (the second one waits, then fails);
- a room type never sells more rooms than it has: _check_type_inventory, serialized per room type
  by hotel.room.type._lock_inventory.

`holds_inventory` says whether a row counts. For stays it follows the reservation status and is only
ever written by hotel.reservation._set_state (and line creation); for blocks it is always True.
"""

from contextlib import contextmanager
from datetime import timedelta

import psycopg2.errors

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .exceptions import NoAvailabilityError, RoomUnavailableError

# Context key that allows writing holds_inventory (set by _set_state, line and block creation).
HOLD_CONTEXT = "hotel_occupancy_hold"
INVENTORY_FIELDS = frozenset({"room_id", "room_type_id", "date_from", "date_to", "holds_inventory"})


class HotelRoomOccupancy(models.Model):
    _name = "hotel.room.occupancy"
    _description = "Room Occupancy (stays and out-of-order blocks)"
    _order = "date_from, id"
    _check_company_auto = True

    kind = fields.Selection([("stay", "Stay"), ("block", "Out of order")], required=True, readonly=True)
    property_id = fields.Many2one("hotel.property", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="property_id.company_id", store=True, index=True)
    room_type_id = fields.Many2one(
        "hotel.room.type", required=True, index=True, ondelete="restrict",
        domain="[('property_id', '=', property_id)]",
    )
    room_id = fields.Many2one(
        "hotel.room", index=True, ondelete="restrict",
        domain="[('property_id', '=', property_id), ('room_type_id', '=', room_type_id)]",
    )
    date_from = fields.Date(string="From", required=True, help="First night.")
    date_to = fields.Date(string="To", required=True, help="Day of departure (not a night).")
    holds_inventory = fields.Boolean(readonly=True, default=False, index=True)
    night_count = fields.Integer(string="Nights", compute="_compute_night_count")

    _dates_check = models.Constraint(
        "CHECK(date_to > date_from)",
        "A stay or block covers at least one night: the end date must be after the start date.",
    )
    # Half-open ranges: a room can be taken again on the day the previous guest leaves.
    _room_no_overlap = models.Constraint(
        "EXCLUDE USING gist (room_id WITH =, daterange(date_from, date_to, '[)') WITH &&)"
        " WHERE (room_id IS NOT NULL AND holds_inventory)",
        "This room is already taken (another stay or an out-of-order block) for some of these nights.",
    )

    @api.depends("date_from", "date_to")
    def _compute_night_count(self):
        for occupancy in self:
            if occupancy.date_from and occupancy.date_to:
                occupancy.night_count = (occupancy.date_to - occupancy.date_from).days
            else:
                occupancy.night_count = 0

    @api.constrains("property_id", "room_type_id", "room_id")
    def _check_room_matches(self):
        for occupancy in self:
            if occupancy.room_type_id.property_id != occupancy.property_id:
                raise ValidationError(self.env._(
                    "Room type %(type)s belongs to another property.", type=occupancy.room_type_id.name,
                ))
            room = occupancy.room_id
            if room and room.property_id != occupancy.property_id:
                raise ValidationError(self.env._("Room %(room)s belongs to another property.", room=room.name))
            if room and room.room_type_id != occupancy.room_type_id:
                raise ValidationError(self.env._(
                    "Room %(room)s is a %(room_type)s, not a %(wanted)s. To give the guest another room "
                    "type, change the room type first.",
                    room=room.name, room_type=room.room_type_id.name, wanted=occupancy.room_type_id.name,
                ))

    # --- writes ---------------------------------------------------------------------

    def _check_hold_allowed(self, vals_list):
        if not self.env.context.get(HOLD_CONTEXT) and any("holds_inventory" in vals for vals in vals_list):
            raise UserError(self.env._(
                "Whether a room counts as taken follows the reservation status; change the status instead.",
            ))

    @api.model_create_multi
    def create(self, vals_list):
        self._check_hold_allowed(vals_list)
        with self._room_conflicts_as_error(vals_list):
            records = super().create(vals_list)
            records.flush_recordset()
        records._check_type_inventory()
        return records

    def write(self, vals):
        self._check_hold_allowed([vals])
        if not INVENTORY_FIELDS & set(vals):
            return super().write(vals)
        with self._room_conflicts_as_error([vals]):
            result = super().write(vals)
            self.flush_recordset()
        self._check_type_inventory()
        return result

    @contextmanager
    def _room_conflicts_as_error(self, vals_list):
        """Turn the exclusion constraint's error into a RoomUnavailableError naming the room and nights."""
        try:
            with self.env.cr.savepoint(flush=False):
                yield
        except psycopg2.errors.ExclusionViolation:
            details = []
            Room = self.env["hotel.room"].sudo()
            for record, vals in self._conflict_candidates(vals_list):
                room = Room.browse(vals.get("room_id", record.room_id.id if record else False))
                date_from = vals.get("date_from", record.date_from if record else None)
                date_to = vals.get("date_to", record.date_to if record else None)
                if room:
                    details.append(self.env._(
                        "room %(room)s from %(from)s to %(to)s", room=room.name, **{"from": date_from, "to": date_to},
                    ))
            self.env.invalidate_all()
            raise RoomUnavailableError(self.env._(
                "Not free: %(details)s. Another stay or an out-of-order block uses it for some of these nights.",
                details="; ".join(details) or self.env._("the chosen room"),
            )) from None

    def _conflict_candidates(self, vals_list):
        if self:  # write: one vals for every record
            return [(record, vals_list[0]) for record in self]
        return [(None, vals) for vals in vals_list]

    def _check_type_inventory(self):
        """No room type may be sold beyond its rooms on any night these rows cover."""
        holding = self.filtered("holds_inventory")
        if not holding:
            return
        holding.room_type_id._lock_inventory()
        for prop in holding.property_id:
            rows = holding.filtered(lambda o: o.property_id == prop)
            availability = prop._availability(
                min(rows.mapped("date_from")), max(rows.mapped("date_to")), rows.room_type_id,
            )
            for occupancy in rows:
                for night in availability[occupancy.room_type_id.id]:
                    if occupancy.date_from <= night["date"] < occupancy.date_to and night["available"] < 0:
                        raise NoAvailabilityError(self.env._(
                            "No %(type)s room left on %(date)s: %(total)s rooms, %(booked)s booked, "
                            "%(blocked)s out of order.",
                            type=occupancy.room_type_id.name, date=night["date"], total=night["total"],
                            booked=night["booked"], blocked=night["blocked"],
                        ))

    # --- helpers ---------------------------------------------------------------------

    def _covers(self, day):
        self.ensure_one()
        return self.date_from <= day < self.date_to

    @staticmethod
    def _nights_between(date_from, date_to):
        return [date_from + timedelta(days=i) for i in range((date_to - date_from).days)]


def write_through_occupancy(records, vals):
    """For models that _inherits hotel.room.occupancy: send every occupancy field in ONE write.

    Odoo writes inherited fields one by one through their related inverse, so moving a stay from
    1-3 to 5-7 would first write date_from=5 with date_to still 3 and break the date check (and the
    exclusion constraint would see half-moved rows). Returns the values left for the model itself."""
    occupancy_vals = {
        name: value for name, value in vals.items()
        if name in records._fields and records._fields[name].inherited
    }
    if occupancy_vals:
        records.occupancy_id.write(occupancy_vals)
    return {name: value for name, value in vals.items() if name not in occupancy_vals}
