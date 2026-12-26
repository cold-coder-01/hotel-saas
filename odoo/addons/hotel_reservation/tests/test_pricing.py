from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import ReservationCase, day


@tagged("post_install", "-at_install")
class TestNightlyPrices(ReservationCase):
    """Prices are fixed per night at confirmation; date changes keep existing nights' prices, price added
    nights at the current rate and delete removed nights."""

    def _prices(self, reservation):
        return [(n.date, n.price) for n in reservation.night_ids.sorted("date")]

    def _set_std_rate(self, weekday, weekend=None):
        line = self.plan_bar.line_ids.filtered(lambda l: l.room_type_id == self.type_std)
        line.write({"weekday_price": weekday, **({"weekend_price": weekend} if weekend is not None else {})})

    def test_draft_has_no_nightly_prices(self):
        self.assertFalse(self.make_reservation(0, 2).night_ids)

    def test_confirm_fixes_weekday_and_weekend_prices(self):
        reservation = self.make_reservation(3, 3, confirm=True)  # Thursday, Friday, Saturday nights
        self.assertEqual(self._prices(reservation), [(day(3), 3000), (day(4), 3300), (day(5), 3300)])
        self.assertEqual(reservation.amount_total, 9600)

    def test_rate_changes_dont_touch_confirmed_prices(self):
        reservation = self.make_reservation(0, 2, confirm=True)
        self._set_std_rate(4000)
        self.assertEqual(self._prices(reservation), [(day(0), 3000), (day(1), 3000)])

    def test_extending_prices_added_nights_at_the_current_rate(self):
        reservation = self.make_reservation(1, 2, confirm=True)      # Tue, Wed at 3000
        self._set_std_rate(3500)
        reservation.write({"arrival_date": day(0), "departure_date": day(4)})
        self.assertEqual(self._prices(reservation), [(day(0), 3500), (day(1), 3000), (day(2), 3000), (day(3), 3500)])
        self.assertEqual((reservation.line_ids.date_from, reservation.line_ids.date_to), (day(0), day(4)))

    def test_shortening_deletes_removed_nights_and_keeps_the_rest(self):
        reservation = self.make_reservation(0, 4, confirm=True)
        self._set_std_rate(3500)
        reservation.write({"arrival_date": day(1), "departure_date": day(3)})
        self.assertEqual(self._prices(reservation), [(day(1), 3000), (day(2), 3000)])
        self.assertEqual(len(self.env["hotel.reservation.night"].search([("reservation_id", "=", reservation.id)])), 2)

    def test_extending_a_checked_in_stay(self):
        reservation = self.make_reservation(0, 2, [(self.type_std, self.room_101)], confirm=True)
        reservation.action_check_in()
        self._set_std_rate(3200)
        reservation.departure_date = day(3)
        self.assertEqual(self._prices(reservation), [(day(0), 3000), (day(1), 3000), (day(2), 3200)])
        with self.assertRaises(UserError):
            reservation.arrival_date = day(-1)

    def test_room_without_a_price_cannot_be_confirmed(self):
        suite = self.env["hotel.room.type"].create({"name": "Suite", "code": "STE", "property_id": self.property.id})
        self.env["hotel.room"].create({"name": "301", "property_id": self.property.id, "room_type_id": suite.id})
        reservation = self.make_reservation(0, 2, [suite])
        with self.assertRaisesRegex(UserError, "no price"):
            reservation.action_confirm()

    def test_rate_plan_must_be_valid_every_night(self):
        self.plan_bar.write({"date_to": day(1)})
        reservation = self.make_reservation(0, 3)
        with self.assertRaisesRegex(UserError, "not valid"):
            reservation.action_confirm()

    def test_rate_plan_is_fixed_once_confirmed(self):
        corp = self.env["hotel.rate.plan"].create({
            "name": "Corporate", "code": "CORP", "property_id": self.property.id,
            "line_ids": [(0, 0, {"room_type_id": self.type_std.id, "weekday_price": 2500})],
        })
        reservation = self.make_reservation(0, 2, confirm=True)
        with self.assertRaises(UserError):
            reservation.rate_plan_id = corp
        reservation.action_reset_to_draft()
        reservation.rate_plan_id = corp
        reservation.action_confirm()
        self.assertEqual([p for _d, p in self._prices(reservation)], [2500, 2500])
