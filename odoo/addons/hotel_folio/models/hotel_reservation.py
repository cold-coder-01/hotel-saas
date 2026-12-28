import logging
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import SQL

from .hotel_folio import FRONT_DESK, MANAGER

_logger = logging.getLogger(__name__)


class HotelReservation(models.Model):
    _inherit = "hotel.reservation"

    folio_ids = fields.One2many("hotel.folio", "reservation_id", string="Folios", readonly=True)
    room_folio_id = fields.Many2one(
        "hotel.folio", string="Room Charges Folio", readonly=True, copy=False, check_company=True,
        help="Where room nights are posted: the stay's own folio, a company folio (folio B) or a master folio.",
    )

    # --- folios follow the status ---------------------------------------------------------------

    def _set_state(self, new_state, **vals):
        result = super()._set_state(new_state, **vals)
        if new_state in ("confirmed", "checked_in"):
            self._ensure_folio()
        return result

    def _ensure_folio(self):
        """Every confirmed stay has a folio billed to the guest; room nights go to it unless routed elsewhere."""
        Folio = self.env["hotel.folio"].sudo()
        for reservation in self.sudo():
            folio = reservation.folio_ids.filtered(lambda f: f.kind == "stay")[:1]
            if not folio:
                folio = Folio.create({
                    "kind": "stay", "reservation_id": reservation.id,
                    "property_id": reservation.property_id.id, "partner_id": reservation.partner_id.id,
                })
            if not reservation.room_folio_id:
                reservation.with_context(hotel_reservation_set_state=True).room_folio_id = folio

    def action_route_room_charges(self, folio):
        """Post the room nights (from now on) to `folio`: another folio of this stay (Front Desk) or a master
        folio (Manager). Nights already posted stay where they are; move them with a transfer."""
        self.ensure_one()
        self.env["hotel.folio"]._check_role(FRONT_DESK, self.env._("route room charges"))
        if folio.kind == "master":
            self.env["hotel.folio"]._check_role(MANAGER, self.env._("route room charges to a master folio"))
        elif folio.reservation_id != self:
            raise UserError(self.env._("Choose a folio of this stay or a master folio."))
        if folio.company_id != self.company_id:
            raise UserError(self.env._("The folio belongs to another company."))
        folio._check_open()
        self.sudo().with_context(hotel_reservation_set_state=True).room_folio_id = folio
        return True

    # --- room-night posting ---------------------------------------------------------------------

    def _lock_for_posting(self):
        """A real row update: two concurrent postings for the same stay can't both read "not posted yet";
        the later one fails with a serialization error and is retried (or skipped by the cron)."""
        if self.ids:
            self.env.cr.execute(SQL("UPDATE hotel_reservation SET write_date = write_date WHERE id IN %s", tuple(self.ids)))

    def _unposted_nights(self, up_to):
        """Nightly prices before `up_to` without a folio charge yet (sudo)."""
        self.ensure_one()
        nights = self.sudo().night_ids.filtered(lambda night: night.date < up_to)
        if not nights:
            return nights
        posted = self.env["hotel.folio.line"].sudo().search([("reservation_night_id", "in", nights.ids)])
        return nights - posted.reservation_night_id

    def _room_charge_vals(self, night, folio):
        line = night.line_id
        product = line.room_type_id.sudo().product_id
        if not product:
            raise UserError(self.env._("Room type %(type)s has no room-night product.", type=line.room_type_id.name))
        taxes = self.company_id._hotel_folio_taxes(product.hotel_service_charge, self.rate_plan_id.sudo().vat_included)
        room = line.room_id.name or line.room_type_id.name
        return {
            "folio_id": folio.id,
            "reservation_id": self.id,
            "date": night.date,
            "kind": "room",
            "product_id": product.id,
            "name": self.env._("Room %(room)s, %(type)s", room=room, type=line.room_type_id.name),
            "quantity": 1.0,
            "price_unit": night.price,
            "tax_ids": [Command.set(taxes.ids)],
            "reservation_night_id": night.id,
            "source_night_id": night.id,
        }

    def _post_room_nights(self, up_to=None):
        """Post the room nights before `up_to` (default: the business date) that aren't posted yet, at the
        price fixed at confirmation. Idempotent: each night is posted once (unique per night, plus a lock).
        In-house guests' nights post after they end, never past the business date (an early departure can
        still release the rest). Checked-out stays post up to their departure."""
        stays = self.filtered(lambda r: r.state in ("checked_in", "checked_out"))
        if not stays:
            return self.env["hotel.folio.line"]
        stays._lock_for_posting()
        stays._ensure_folio()
        vals_list = []
        for reservation in stays.sudo():
            limit = min(up_to or reservation.departure_date, reservation.departure_date)
            if reservation.state == "checked_in":
                limit = min(limit, reservation.property_id._business_date())
            nights = reservation._unposted_nights(limit)
            if not nights:
                continue
            folio = reservation.room_folio_id
            if folio.state != "open":
                raise UserError(self.env._(
                    "Room charges of %(name)s go to folio %(folio)s, which is already invoiced. Route them to "
                    "another folio first.", name=reservation.name, folio=folio.name,
                ))
            vals_list += [reservation._room_charge_vals(night, folio) for night in nights.sorted("date")]
        return self.env["hotel.folio.line"].sudo().create(vals_list)

    @api.model
    def _cron_post_room_nights(self):
        """Hourly job: post the ended nights (last night, any missed one) of in-house guests. hotel_audit's night audit
        will call _post_room_nights itself."""
        for reservation in self.sudo().search([("state", "=", "checked_in")]):
            try:
                with self.env.cr.savepoint():
                    reservation._post_room_nights()
            except Exception:
                _logger.exception("Posting room nights of %s failed", reservation.name)

    # --- check-out ------------------------------------------------------------------------------

    def action_check_out(self):
        """Check-out posts the remaining nights, then invoices every open stay folio. Refused with
        FolioUnsettledError while a folio has a balance, unless it is billed to a city-ledger company."""
        self.ensure_one()
        if self.state == "checked_in":
            # Checked before anything changes, on the balances check-out will produce.
            self._check_out_folios()._check_settled(self._check_out_balances())
        result = super().action_check_out()
        self._post_room_nights(self.departure_date)
        folios = self._check_out_folios()
        folios._check_settled()
        folios._invoice()
        return result

    def _check_out_folios(self):
        return self.folio_ids.filtered(lambda f: f.kind == "stay" and f.state == "open")

    def _check_out_balances(self):
        """{folio: balance once the nights a check-out today posts are posted} for the stay's open folios."""
        self.ensure_one()
        folios = self._check_out_folios()
        balances = {folio: folio._fresh_balance() for folio in folios}
        for charge in self._pending_room_charges():
            if charge["folio"] in balances:
                balances[charge["folio"]] += charge["price_total"]
        return {folio: folio.currency_id.round(balance) for folio, balance in balances.items()}

    def _check_out_departure(self):
        """The departure a check-out today would keep (early departure keeps at least one night)."""
        self.ensure_one()
        today = self.property_id._business_date()
        if today < self.departure_date:
            return max(today, self.arrival_date + timedelta(days=1))
        return self.departure_date

    def _pending_room_charges(self):
        """Nights not posted yet that check-out today would post: [{"night", "folio", amounts...}]."""
        self.ensure_one()
        if self.state not in ("confirmed", "checked_in"):
            return []
        departure = self._check_out_departure() if self.state == "checked_in" else self.departure_date
        Line = self.env["hotel.folio.line"]
        result = []
        for night in self._unposted_nights(departure).sorted("date"):
            product = night.line_id.room_type_id.sudo().product_id
            taxes = self.company_id._hotel_folio_taxes(product.hotel_service_charge, self.rate_plan_id.sudo().vat_included)
            amounts = Line._amounts_for(taxes, night.price, 1.0, self.company_id, self.currency_id)
            result.append({"night": night, "folio": self.sudo().room_folio_id, **amounts})
        return result

    def _allowed_actions(self):
        actions = super()._allowed_actions()
        if self.state in ("confirmed", "checked_in"):
            actions.append("take_payment")
        return actions
