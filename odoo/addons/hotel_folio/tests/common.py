from odoo.addons.hotel_reservation.tests.common import ReservationCase, day


class FolioCase(ReservationCase):
    """ReservationCase with the hotel accounting set up on the test company (round per line, service
    charge and VAT-inclusive taxes, payment journals, service products), a VAT-exclusive CORP plan
    (Standard 1000) and clean rooms."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.tax_calculation_rounding_method = "round_per_line"
        cls.company._hotel_folio_setup()
        products = cls.env["product.product"].search([("company_id", "=", cls.company.id), ("hotel_service_type", "!=", False)])
        cls.restaurant = products.filtered(lambda p: p.hotel_service_type == "restaurant")
        cls.minibar = products.filtered(lambda p: p.hotel_service_type == "minibar")
        cls.laundry = products.filtered(lambda p: p.hotel_service_type == "laundry")
        cls.plan_corp = cls.env["hotel.rate.plan"].create({
            "name": "Corporate", "code": "CORP", "property_id": cls.property.id, "vat_included": False,
            "line_ids": [
                (0, 0, {"room_type_id": cls.type_std.id, "weekday_price": 1000, "weekend_price": 1000}),
                (0, 0, {"room_type_id": cls.type_dlx.id, "weekday_price": 2000}),
            ],
        })
        cls.travel_co = cls.env["res.partner"].create({"name": "Ethio Travel PLC", "is_company": True})
        (cls.room_101 | cls.room_102 | cls.room_201).write({"housekeeping_state": "clean"})

    def stay(self, arrival=0, nights=2, room=None, plan=None, check_in=True):
        """A confirmed (and by default checked-in) stay in `room` (default 101)."""
        room = room or self.room_101
        reservation = self.make_reservation(
            arrival=arrival, nights=nights, lines=[(room.room_type_id, room)], confirm=True,
            rate_plan_id=(plan or self.plan_bar).id,
        )
        if check_in:
            reservation.action_check_in()
        return reservation

    def folio(self, reservation):
        return reservation.room_folio_id

    def pay(self, folio, amount, method="cash", reference=None, user=None):
        folio = folio.with_user(user or self.front_desk)
        if method != "cash" and reference is None:
            reference = "TX-1"
        return folio.action_register_payment(method, amount, reference)

    def assertAmounts(self, record, subtotal, service_charge, vat, total):
        self.assertEqual(
            (record.price_subtotal if record._name == "hotel.folio.line" else record.amount_untaxed,
             record.amount_service_charge, record.amount_vat,
             record.price_total if record._name == "hotel.folio.line" else record.amount_total),
            (subtotal, service_charge, vat, total),
        )


__all__ = ["FolioCase", "day"]
