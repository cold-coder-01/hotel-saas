from odoo.tests import tagged

from .common import FolioCase, day


@tagged("post_install", "-at_install")
class TestDashboard(FolioCase):
    """Occupancy, ADR, RevPAR and revenue from posted, not voided folio charges."""

    def test_kpis_from_posted_nights(self):
        first = self.stay(nights=2, plan=self.plan_corp)
        second = self.stay(nights=1, room=self.room_201)
        self.env["hotel.room.block"].create({"room_id": self.room_102.id, "reason": "Paint", "date_from": day(0), "date_to": day(1)})
        self.set_today(day(1))
        (first | second)._post_room_nights()
        first.room_folio_id.with_user(self.front_desk).action_add_charge(self.restaurant, 500.0)
        kpis = self.property._dashboard()["last_night"]
        # last night: 3 rooms, 102 out of order -> 2 available, both sold
        self.assertEqual((kpis["rooms_available"], kpis["rooms_sold"], kpis["occupancy"]), (2, 2, 100.0))
        dlx_net = second.room_folio_id.line_ids.price_subtotal  # 5000 VAT-inclusive -> before SC and VAT
        self.assertEqual(kpis["room_revenue"], round(1000.0 + dlx_net, 2))
        self.assertEqual(kpis["adr"], self.company.currency_id.round((1000.0 + dlx_net) / 2))
        self.assertEqual(kpis["revpar"], self.company.currency_id.round((1000.0 + dlx_net) / 2))
        self.assertEqual(kpis["total_revenue"], 0.0 + round(1000.0 + dlx_net, 2), "the dinner is today's, not last night's")
        voided = first.room_folio_id.line_ids.filtered(lambda l: l.kind == "room")
        first.room_folio_id.with_user(self.manager).action_void_lines(voided, "Complimentary")
        kpis = self.property._kpis(day(0), day(1))
        self.assertEqual(kpis["rooms_sold"], 1)

    def test_split_room_night_counts_once(self):
        reservation = self.stay(nights=1)
        self.set_today(day(1))
        reservation._post_room_nights()
        folio = reservation.room_folio_id
        folio.with_user(self.front_desk).action_split_line(folio.line_ids, amount=1000.0)
        kpis = self.property._kpis(day(0), day(1))
        self.assertEqual(kpis["rooms_sold"], 1)
        self.assertEqual(kpis["rooms_available"], 3)
