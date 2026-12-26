from odoo import fields, models


class HotelReservationNight(models.Model):
    """The price of one night of one room line, fixed when the reservation is confirmed (or when the
    night is added later). hotel_folio posts these. Written only by hotel.reservation.line._sync_nights."""

    _name = "hotel.reservation.night"
    _description = "Reservation Nightly Price"
    _order = "date, id"
    _check_company_auto = True

    line_id = fields.Many2one("hotel.reservation.line", required=True, index=True, ondelete="cascade")
    reservation_id = fields.Many2one(related="line_id.reservation_id", store=True, index=True)
    company_id = fields.Many2one(related="line_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="line_id.currency_id")
    date = fields.Date(required=True)
    price = fields.Monetary(required=True, currency_field="currency_id")

    _line_date_uniq = models.Constraint("UNIQUE(line_id, date)", "A room line has one price per night.")
