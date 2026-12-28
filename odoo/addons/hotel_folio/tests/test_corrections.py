from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import FolioCase, day


@tagged("post_install", "-at_install")
class TestCorrections(FolioCase):
    """Transfers and splits keep the totals; voids are Manager only and stay visible."""

    def setUp(self):
        super().setUp()
        self.reservation = self.stay(nights=2)
        self.set_today(day(2))
        self.reservation._post_room_nights()
        self.guest_folio = self.reservation.room_folio_id
        self.dinner = self.guest_folio.with_user(self.front_desk).action_add_charge(self.restaurant, 450.0, 2)

    def total(self, *folios):
        return round(sum(folio.amount_total for folio in folios), 2)

    def test_transfer_within_the_stay_keeps_the_total(self):
        before = self.guest_folio.amount_total
        company_folio = self.env["hotel.folio"].with_user(self.front_desk)._hotel_create(self.travel_co, reservation=self.reservation)
        rooms = self.guest_folio.line_ids.filtered(lambda l: l.kind == "room")
        self.guest_folio.with_user(self.front_desk).action_transfer_lines(rooms, company_folio)
        self.assertEqual(company_folio.line_ids, rooms)
        self.assertEqual(rooms.transferred_from_id, self.guest_folio)
        self.assertEqual(self.total(self.guest_folio, company_folio), before)
        self.assertEqual(self.guest_folio.amount_total, self.dinner.price_total)

    def test_transfer_to_a_master_folio_is_manager_only(self):
        master = self.env["hotel.folio"].with_user(self.manager)._hotel_create(self.travel_co, property_=self.property)
        with self.assertRaises(AccessError):
            self.guest_folio.with_user(self.front_desk).action_transfer_lines(self.dinner, master)
        with self.assertRaises(AccessError):
            self.env["hotel.folio"].with_user(self.front_desk)._hotel_create(self.travel_co, property_=self.property)
        self.guest_folio.with_user(self.manager).action_transfer_lines(self.dinner, master)
        self.assertEqual(self.dinner.folio_id, master)
        self.assertEqual(self.dinner.reservation_id, self.reservation, "the charge still belongs to the stay")

    def test_transfer_needs_charges_of_the_folio(self):
        other = self.stay(room=self.room_201, arrival=2, nights=1, check_in=False)
        with self.assertRaises(UserError):
            other.room_folio_id.with_user(self.manager).action_transfer_lines(self.dinner, self.guest_folio)
        with self.assertRaises(AccessError):
            self.guest_folio.with_user(self.front_desk).action_transfer_lines(self.dinner, other.room_folio_id)

    def test_split_by_amount_and_quantity_keep_the_total(self):
        before = self.guest_folio.amount_total
        part = self.guest_folio.with_user(self.front_desk).action_split_line(self.dinner, quantity=1)
        self.assertEqual((self.dinner.quantity, part.quantity), (1.0, 1.0))
        self.assertEqual(self.guest_folio.amount_total, before)
        room = self.guest_folio.line_ids.filtered(lambda l: l.kind == "room")[0]
        piece = self.guest_folio.with_user(self.front_desk).action_split_line(room, amount=1265.0)
        self.assertEqual((room.price_unit, piece.price_unit), (1735.0, 1265.0))
        self.assertEqual(piece.source_night_id, room.source_night_id)
        self.assertFalse(piece.reservation_night_id)
        self.assertEqual(self.guest_folio.amount_total, before)
        self.assertAmounts(piece, 1000.0, 100.0, 165.0, 1265.0)
        with self.assertRaises(UserError):
            self.guest_folio.with_user(self.front_desk).action_split_line(room, amount=1735.0)
        with self.assertRaises(UserError):
            self.guest_folio.with_user(self.front_desk).action_split_line(part, quantity=1)

    def test_void_is_manager_only_and_needs_a_reason(self):
        before = self.guest_folio.amount_total
        with self.assertRaises(AccessError):
            self.guest_folio.with_user(self.front_desk).action_void_lines(self.dinner, "wrong room")
        with self.assertRaises(UserError):
            self.guest_folio.with_user(self.manager).action_void_lines(self.dinner, " ")
        self.guest_folio.with_user(self.manager).action_void_lines(self.dinner, "Posted to the wrong room")
        self.assertTrue(self.dinner.voided)
        self.assertEqual((self.dinner.voided_by_id, self.dinner.void_reason), (self.manager, "Posted to the wrong room"))
        self.assertEqual(self.guest_folio.amount_total, round(before - self.dinner.price_total, 2))
        self.assertIn(self.dinner, self.guest_folio.line_ids, "voided charges stay on the folio")
        with self.assertRaises(UserError):
            self.guest_folio.with_user(self.manager).action_void_lines(self.dinner, "again")
        with self.assertRaises(UserError):
            self.guest_folio.with_user(self.manager).action_transfer_lines(
                self.dinner, self.env["hotel.folio"].with_user(self.front_desk)._hotel_create(self.travel_co, reservation=self.reservation))

    def test_voided_night_is_not_posted_again_nor_invoiced(self):
        night = self.guest_folio.line_ids.filtered(lambda l: l.kind == "room")[:1]
        self.guest_folio.with_user(self.manager).action_void_lines(night, "Complimentary night")
        self.reservation._post_room_nights()
        self.assertEqual(len(self.guest_folio.line_ids.filtered(lambda l: l.kind == "room")), 2)
        self.pay(self.guest_folio, self.guest_folio.balance)
        self.reservation.with_user(self.front_desk).action_check_out()
        invoice = self.guest_folio.sudo().invoice_id
        self.assertEqual(len(invoice.invoice_line_ids), 2)
        self.assertEqual(invoice.amount_total, self.guest_folio.amount_total)
