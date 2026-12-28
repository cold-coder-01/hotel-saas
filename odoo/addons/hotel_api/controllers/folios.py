"""Folios: charges, payments, transfers, splits, voids, invoices; services and payment methods; the
owner dashboard.

Front Desk and above (Housekeeping gets 403). Voids, refunds, master folios and transfers to them are
Manager only; hotel_folio checks every role again. Staff have no accounting rights: payments and
invoices are read here as sudo and only the fields below leave Odoo.
"""

from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request

from odoo.addons.hotel_folio.models.account_journal import PAYMENT_METHODS

from .common import API, ApiError, api_route, get_visible, json_response, query_enum_list, query_int, read_body
from .reservations import ROUTE, _bad, body_enum, body_int, body_record, body_text
from .serializers import folio_payload, folio_summary, pending_charge_payload

MANAGER = "hotel_base.group_hotel_manager"
AMOUNT_MAX = 100_000_000


def _require_folios():
    if not request.env["hotel.folio"].has_access("read"):
        raise AccessError(request.env._("Folios are only open to Front Desk and managers."))


def _require_manager():
    _require_folios()
    if not request.env.user.has_group(MANAGER):
        raise AccessError(request.env._("Only managers can do this."))


def body_amount(body, key, required=True):
    value = body.get(key)
    if value is None:
        if required:
            raise _bad(f"{key} is required")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= AMOUNT_MAX:
        raise _bad(f"{key} must be a positive number")
    return float(value)


def _folio(folio_id):
    return get_visible("hotel.folio", folio_id)


class HotelFoliosApi(http.Controller):

    # --- reading --------------------------------------------------------------------------------

    @http.route(f"{API}/reservations/<int:reservation_id>/folios", methods=["GET"], **ROUTE)
    @api_route
    def reservation_folios(self, reservation_id, **_query):
        """The stay's folios with lines and payments, the nights not posted yet and, for an in-house
        guest, what each folio would owe at a check-out today."""
        _require_folios()
        reservation = get_visible("hotel.reservation", reservation_id)
        folios = reservation.folio_ids.sorted("id")
        pending = reservation._pending_room_charges()
        due = reservation._check_out_balances() if reservation.state == "checked_in" else {}
        # The room folio may be a master folio of another stay group: show it too.
        routed = reservation.room_folio_id
        return json_response({
            "reservation": {"id": reservation.id, "name": reservation.name, "state": reservation.state},
            "room_folio_id": routed.id or None,
            "folios": [folio_payload(folio, balance_due=due.get(folio)) for folio in folios],
            "room_folio": folio_summary(routed) if routed and routed not in folios else None,
            "pending_nights": [pending_charge_payload(charge) for charge in pending],
        })

    @http.route(f"{API}/folios/<int:folio_id>", methods=["GET"], **ROUTE)
    @api_route
    def folio(self, folio_id, **_query):
        _require_folios()
        return json_response({"folio": folio_payload(_folio(folio_id))})

    @http.route(f"{API}/folios", methods=["GET"], **ROUTE)
    @api_route
    def folios(self, **_query):
        """Master folios (Manager): ?property_id=&state=open,invoiced."""
        _require_manager()
        domain = [("kind", "=", "master")]
        property_id = query_int("property_id")
        if property_id:
            domain.append(("property_id", "=", get_visible("hotel.property", property_id).id))
        states = query_enum_list("state", ["open", "invoiced"])
        if states:
            domain.append(("state", "in", states))
        folios = request.env["hotel.folio"].search(domain, limit=200)
        return json_response({"folios": [folio_summary(folio) for folio in folios]})

    # --- creating and routing -------------------------------------------------------------------

    @http.route(f"{API}/folios", methods=["POST"], **ROUTE)
    @api_route
    def create_folio(self, **_query):
        """{reservation_id, partner_id, route_room_charges?} adds a folio to a stay (e.g. bill to company);
        {property_id, partner_id, note?} opens a master folio (Manager)."""
        _require_folios()
        body = read_body()
        partner = body_record(body, "partner_id", "res.partner", required=True)
        reservation = body_record(body, "reservation_id", "hotel.reservation")
        prop = body_record(body, "property_id", "hotel.property")
        if not reservation and not prop:
            raise _bad("reservation_id or property_id is required")
        Folio = request.env["hotel.folio"]
        folio = Folio._hotel_create(partner, reservation=reservation or None, property_=prop or None,
                                    note=body_text(body, "note"))
        if reservation and body.get("route_room_charges"):
            reservation.action_route_room_charges(folio)
        return json_response({"folio": folio_payload(folio)}, status=201)

    @http.route(f"{API}/reservations/<int:reservation_id>/room-folio", methods=["POST"], **ROUTE)
    @api_route
    def route_room_charges(self, reservation_id, **_query):
        """{folio_id}: post the stay's next room nights to this folio."""
        _require_folios()
        reservation = get_visible("hotel.reservation", reservation_id)
        folio = body_record(read_body(), "folio_id", "hotel.folio", required=True)
        reservation.action_route_room_charges(folio)
        return json_response({"room_folio_id": reservation.room_folio_id.id})

    # --- charges --------------------------------------------------------------------------------

    @http.route(f"{API}/folios/<int:folio_id>/charges", methods=["POST"], **ROUTE)
    @api_route
    def add_charge(self, folio_id, **_query):
        """{product_id, price_unit, quantity?, description?}"""
        _require_folios()
        body = read_body()
        folio = _folio(folio_id)
        product = body_record(body, "product_id", "product.product", required=True)
        quantity = body.get("quantity", 1)
        if isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or not 0 < quantity <= 1000:
            raise _bad("quantity must be a positive number")
        folio.action_add_charge(product, body_amount(body, "price_unit"), float(quantity), body_text(body, "description"))
        return json_response({"folio": folio_payload(folio)}, status=201)

    @http.route(f"{API}/folios/<int:folio_id>/transfer", methods=["POST"], **ROUTE)
    @api_route
    def transfer(self, folio_id, **_query):
        """{line_ids: [...], target_folio_id}"""
        _require_folios()
        body = read_body()
        folio = _folio(folio_id)
        line_ids = body.get("line_ids")
        if not isinstance(line_ids, list) or not line_ids or not all(isinstance(i, int) and i > 0 for i in line_ids):
            raise _bad("line_ids must be a non-empty list of ids")
        lines = request.env["hotel.folio.line"].search([("id", "in", line_ids)])
        if len(lines) != len(set(line_ids)):
            raise ApiError(404, "not_found", "Record not found")
        target = body_record(body, "target_folio_id", "hotel.folio", required=True)
        folio.action_transfer_lines(lines, target)
        return json_response({"folio": folio_payload(folio), "target": folio_summary(target)})

    @http.route(f"{API}/folio-lines/<int:line_id>/split", methods=["POST"], **ROUTE)
    @api_route
    def split_line(self, line_id, **_query):
        """{quantity} or {amount}: split part of a charge off into a new line on the same folio."""
        _require_folios()
        body = read_body()
        line = get_visible("hotel.folio.line", line_id)
        quantity = body_amount(body, "quantity", required=False)
        amount = body_amount(body, "amount", required=False)
        new_line = line.folio_id.action_split_line(line, quantity=quantity, amount=amount)
        return json_response({"folio": folio_payload(line.folio_id), "new_line_id": new_line.id}, status=201)

    @http.route(f"{API}/folio-lines/<int:line_id>/void", methods=["POST"], **ROUTE)
    @api_route
    def void_line(self, line_id, **_query):
        """{reason}: Manager."""
        _require_folios()
        line = get_visible("hotel.folio.line", line_id)
        reason = body_text(read_body(), "reason")
        if not reason:
            raise _bad("reason is required")
        line.folio_id.action_void_lines(line, reason)
        return json_response({"folio": folio_payload(line.folio_id)})

    # --- payments and invoices ------------------------------------------------------------------

    @http.route(f"{API}/folios/<int:folio_id>/payments", methods=["POST"], **ROUTE)
    @api_route
    def take_payment(self, folio_id, **_query):
        """{method, amount, reference?}: reference required except for cash."""
        _require_folios()
        body = read_body()
        folio = _folio(folio_id)
        method = body_enum(body, "method", [code for code, _label in PAYMENT_METHODS])
        if not method:
            raise _bad("method is required")
        folio.action_register_payment(method, body_amount(body, "amount"), body_text(body, "reference"))
        return json_response({"folio": folio_payload(folio)}, status=201)

    @http.route(f"{API}/folios/<int:folio_id>/refunds", methods=["POST"], **ROUTE)
    @api_route
    def refund(self, folio_id, **_query):
        """{method, amount, reference?}: Manager."""
        _require_folios()
        body = read_body()
        folio = _folio(folio_id)
        method = body_enum(body, "method", [code for code, _label in PAYMENT_METHODS])
        if not method:
            raise _bad("method is required")
        folio.action_refund(method, body_amount(body, "amount"), body_text(body, "reference"))
        return json_response({"folio": folio_payload(folio)}, status=201)

    @http.route(f"{API}/folios/<int:folio_id>/invoice", methods=["POST"], **ROUTE)
    @api_route
    def invoice(self, folio_id, **_query):
        """Invoice a master folio (Manager). Stay folios are invoiced by check-out."""
        _require_folios()
        folio = _folio(folio_id)
        folio.action_invoice()
        return json_response({"folio": folio_payload(folio)})

    @http.route(f"{API}/folios/<int:folio_id>/invoice.pdf", methods=["GET"], **ROUTE)
    @api_route
    def invoice_pdf(self, folio_id, **_query):
        _require_folios()
        pdf, name = _folio(folio_id)._invoice_pdf()
        filename = "".join(c if c.isalnum() or c in "-_" else "_" for c in name) + ".pdf"
        return request.make_response(pdf, headers=[
            ("Content-Type", "application/pdf"),
            ("Content-Disposition", f'inline; filename="{filename}"'),
            ("Cache-Control", "no-store"),
        ])

    # --- reference data -------------------------------------------------------------------------

    @http.route(f"{API}/payment-methods", methods=["GET"], **ROUTE)
    @api_route
    def payment_methods(self, **_query):
        _require_folios()
        journals = request.env["account.journal"].sudo().search([
            ("company_id", "in", request.env.companies.ids), ("hotel_payment_method", "!=", False),
        ])
        available = set(journals.mapped("hotel_payment_method"))
        return json_response({"payment_methods": [
            {"code": code, "name": label, "reference_required": code != "cash"}
            for code, label in PAYMENT_METHODS if code in available
        ]})

    @http.route(f"{API}/services", methods=["GET"], **ROUTE)
    @api_route
    def services(self, **_query):
        _require_folios()
        products = request.env["product.product"].search([
            ("hotel_service_type", "not in", (False, "room")), ("sale_ok", "=", True),
            ("company_id", "in", (False, *request.env.companies.ids)),
        ], order="name")
        return json_response({"services": [{
            "id": product.id,
            "name": product.name,
            "type": product.hotel_service_type,
            "service_charge": product.hotel_service_charge,
            "price_included": product.hotel_price_included,
            "list_price": product.list_price or None,
        } for product in products]})

    @http.route(f"{API}/bill-to-partners", methods=["GET"], **ROUTE)
    @api_route
    def bill_to_partners(self, **_query):
        """Companies a folio can be billed to: ?q= (name)."""
        _require_folios()
        domain = [("is_company", "=", True)]
        q = (request.httprequest.args.get("q") or "").strip()[:100]
        if q:
            domain.append(("name", "ilike", q))
        partners = request.env["res.partner"].search(domain, order="name", limit=20)
        return json_response({"partners": [
            {"id": partner.id, "name": partner.name, "city_ledger": bool(partner.sudo().hotel_city_ledger)}
            for partner in partners
        ]})

    @http.route(f"{API}/dashboard", methods=["GET"], **ROUTE)
    @api_route
    def dashboard(self, **_query):
        """Occupancy, ADR, RevPAR and revenue from posted folio charges (Manager and Owner)."""
        _require_manager()
        property_id = query_int("property_id")
        if not property_id:
            raise _bad("property_id is required")
        prop = get_visible("hotel.property", property_id)
        data = prop._dashboard()

        def period(kpis):
            return {**kpis, "date_from": kpis["date_from"].isoformat(), "date_to": kpis["date_to"].isoformat()}

        return json_response({
            "property": {"id": prop.id, "name": prop.name},
            "currency": prop.currency_id.name,
            "business_date": data["business_date"].isoformat(),
            "last_night": period(data["last_night"]),
            "month_to_date": period(data["month_to_date"]),
        })
