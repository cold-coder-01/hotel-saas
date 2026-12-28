from datetime import timedelta

from odoo import models
from odoo.tools import SQL


class HotelProperty(models.Model):
    _inherit = "hotel.property"

    def _kpis(self, date_from, date_to):
        """Room KPIs of the nights in [date_from, date_to) from posted, not voided folio charges (revenue
        before service charge and VAT). Rooms available = active rooms minus out-of-order rooms per night."""
        self.ensure_one()
        currency = self.company_id.currency_id
        nights = max((date_to - date_from).days, 0)
        available = 0
        if nights:
            for per_night in self.sudo()._availability(date_from, date_to).values():
                available += sum(row["total"] - row["blocked"] for row in per_night)
        self.env["hotel.folio.line"].flush_model()
        self.env.cr.execute(SQL(
            """
            SELECT count(DISTINCT source_night_id) FILTER (WHERE kind = 'room'),
                   COALESCE(sum(price_subtotal) FILTER (WHERE kind = 'room'), 0),
                   COALESCE(sum(price_subtotal), 0)
              FROM hotel_folio_line
             WHERE property_id = %(property)s AND NOT COALESCE(voided, false)
               AND date >= %(from)s AND date < %(to)s
            """,
            property=self.id, **{"from": date_from, "to": date_to},
        ))
        sold, room_revenue, revenue = self.env.cr.fetchone()
        room_revenue, revenue = float(room_revenue), float(revenue)
        return {
            "date_from": date_from,
            "date_to": date_to - timedelta(days=1) if nights else date_from,
            "rooms_available": available,
            "rooms_sold": sold,
            "occupancy": round(100.0 * sold / available, 1) if available else 0.0,
            "adr": currency.round(room_revenue / sold) if sold else 0.0,
            "revpar": currency.round(room_revenue / available) if available else 0.0,
            "room_revenue": currency.round(room_revenue),
            "total_revenue": currency.round(revenue),
        }

    def _dashboard(self):
        """Last night and month to date (both up to the business date, exclusive: nights post after they end)."""
        self.ensure_one()
        today = self._business_date()
        month_start = today.replace(day=1) if today.day > 1 else (today - timedelta(days=1)).replace(day=1)
        return {
            "business_date": today,
            "last_night": self._kpis(today - timedelta(days=1), today),
            "month_to_date": self._kpis(month_start, today),
        }
