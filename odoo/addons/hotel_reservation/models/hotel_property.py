from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from odoo import models
from odoo.tools import SQL


class HotelProperty(models.Model):
    _inherit = "hotel.property"

    def _business_date(self):
        """The property's "today" in its own timezone. hotel_audit will later replace this with the
        night-audit business date, so every caller goes through this method."""
        self.ensure_one()
        return datetime.now(ZoneInfo(self.tz or "Africa/Addis_Ababa")).date()

    def _availability(self, date_from, date_to, room_types=None):
        """Per room type and night in [date_from, date_to): total, booked, blocked and available rooms.

        total = active rooms of the type; booked = stays holding inventory (with or without a room);
        blocked = out-of-order blocks. Returns {room_type_id: [{"date", "total", "booked", "blocked",
        "available"}, ...]}. Raw SQL: callers pass room types the user can see (record rules applied).
        """
        self.ensure_one()
        if room_types is None:
            room_types = self.env["hotel.room.type"].search([("property_id", "=", self.id)])
        result = {room_type.id: [] for room_type in room_types}
        if not room_types or date_to <= date_from:
            return result
        self.env["hotel.room.occupancy"].flush_model()
        self.env["hotel.room"].flush_model(["active", "room_type_id"])
        self.env.cr.execute(SQL(
            """
            WITH nights AS (
                SELECT d::date AS night FROM generate_series(%(from)s::date, %(last)s::date, interval '1 day') d
            ), totals AS (
                SELECT room_type_id, count(*) AS total FROM hotel_room
                 WHERE active AND room_type_id IN %(types)s GROUP BY room_type_id
            )
            SELECT rt.id, n.night, COALESCE(t.total, 0),
                   count(o.id) FILTER (WHERE o.kind = 'stay'),
                   count(o.id) FILTER (WHERE o.kind = 'block')
              FROM hotel_room_type rt
              CROSS JOIN nights n
              LEFT JOIN totals t ON t.room_type_id = rt.id
              LEFT JOIN hotel_room_occupancy o
                     ON o.room_type_id = rt.id AND o.holds_inventory
                    AND o.date_from <= n.night AND o.date_to > n.night
                    AND (o.room_id IS NULL OR EXISTS (SELECT 1 FROM hotel_room r WHERE r.id = o.room_id AND r.active))
             WHERE rt.id IN %(types)s
             GROUP BY rt.id, n.night, t.total
             ORDER BY rt.id, n.night
            """,
            **{"from": date_from, "last": date_to - timedelta(days=1), "types": tuple(room_types.ids)},
        ))
        for type_id, night, total, booked, blocked in self.env.cr.fetchall():
            result[type_id].append({
                "date": night, "total": total, "booked": booked, "blocked": blocked,
                "available": total - booked - blocked,
            })
        return result
