from datetime import date

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import HotelBaseCase

THURSDAY = date(2027, 1, 7)
FRIDAY = date(2027, 1, 8)
SATURDAY = date(2027, 1, 9)
SUNDAY = date(2027, 1, 10)


@tagged("post_install", "-at_install")
class TestPricing(HotelBaseCase):

    def test_calendar_assumptions(self):
        self.assertEqual([d.weekday() for d in (THURSDAY, FRIDAY, SATURDAY, SUNDAY)], [3, 4, 5, 6])

    def test_weekday_and_weekend_fri_sat(self):
        price = self.plan_bar._get_night_price
        self.assertEqual(price(self.type_std, THURSDAY), 3000)
        self.assertEqual(price(self.type_std, FRIDAY), 3300)
        self.assertEqual(price(self.type_std, SATURDAY), 3300)
        self.assertEqual(price(self.type_std, SUNDAY), 3000)

    def test_weekend_sat_sun(self):
        self.property.weekend_nights = "sat_sun"
        price = self.plan_bar._get_night_price
        self.assertEqual(price(self.type_std, FRIDAY), 3000)
        self.assertEqual(price(self.type_std, SATURDAY), 3300)
        self.assertEqual(price(self.type_std, SUNDAY), 3300)

    def test_no_weekend_pricing(self):
        self.property.weekend_nights = "none"
        self.assertEqual(self.plan_bar._get_night_price(self.type_std, SATURDAY), 3000)

    def test_empty_weekend_price_falls_back_to_weekday(self):
        self.assertEqual(self.plan_bar._get_night_price(self.type_dlx, SATURDAY), 5000)

    def test_validity_period(self):
        self.plan_bar.write({"date_from": date(2027, 1, 1), "date_to": date(2027, 1, 8)})
        self.assertEqual(self.plan_bar._get_night_price(self.type_std, date(2027, 1, 1)), 3300)  # Friday
        self.assertEqual(self.plan_bar._get_night_price(self.type_std, FRIDAY), 3300)  # last valid night
        with self.assertRaises(UserError):
            self.plan_bar._get_night_price(self.type_std, SATURDAY)
        with self.assertRaises(UserError):
            self.plan_bar._get_night_price(self.type_std, date(2026, 12, 31))

    def test_missing_room_type_line(self):
        suite = self.env["hotel.room.type"].create({"name": "Suite", "code": "STE", "property_id": self.property.id})
        with self.assertRaises(UserError):
            self.plan_bar._get_night_price(suite, THURSDAY)

    def test_archived_plan_ignored(self):
        self.plan_bar.action_archive()
        with self.assertRaises(UserError):
            self.plan_bar._get_night_price(self.type_std, THURSDAY)
