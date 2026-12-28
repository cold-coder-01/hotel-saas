"""Availability, tape chart, reservations (with check-in / check-out), guests and out-of-order blocks.

Routes run as the calling user. Reservations, guests and availability are for Front Desk and above
(the reservation models are not readable by Housekeeping, so their routes answer 403); out-of-order
blocks are also open to Housekeeping. Business rules live in hotel_reservation; this file only
parses input and shapes output.
"""

from datetime import date

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.http import request

from odoo.addons.hotel_reservation.models.hotel_reservation import SOURCES, STATES
from odoo.addons.hotel_reservation.models.res_partner import ID_TYPES

from .common import API, ApiError, api_route, get_visible, json_response, query_date, query_enum_list, query_int, read_body
from .serializers import (
    block_payload, guest_payload, rate_plan_payload, reservation_payload, reservation_summary,
)

ROUTE = {"type": "http", "auth": "bearer", "csrf": False, "save_session": False}
MAX_AVAILABILITY_NIGHTS = 92
MAX_TAPE_CHART_DAYS = 62
TEXT_MAX = 200
NOTES_MAX = 2000
RESERVATION_VIEWS = ("arrivals", "departures", "in_house")
ACTIONS = ("confirm", "cancel", "no-show", "reset-to-draft", "check-in", "check-out", "move-room")
GUEST_KEYS = {"name", "phone", "email", "nationality_id", "id_type", "id_number"}
ROOM_ORDER = "floor_id, sequence, name"


# --- body parsing -------------------------------------------------------------------------------

def _bad(message):
    return ApiError(400, "bad_request", message)


def body_date(body, key, required=False):
    value = body.get(key)
    if value in (None, ""):
        if required:
            raise _bad(f"{key} is required")
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise _bad(f"{key} must be a date (YYYY-MM-DD)") from None


def body_int(body, key, required=False, minimum=0):
    value = body.get(key)
    if value is None:
        if required:
            raise _bad(f"{key} is required")
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise _bad(f"{key} must be an integer >= {minimum}")
    return value


def body_text(body, key, max_length=TEXT_MAX):
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _bad(f"{key} must be a string")
    value = value.strip()
    if len(value) > max_length:
        raise _bad(f"{key} is limited to {max_length} characters")
    return value


def body_enum(body, key, allowed):
    value = body.get(key)
    if value is None:
        return None
    if value not in allowed:
        raise _bad(f"{key} must be one of: {', '.join(allowed)}")
    return value


def body_record(body, key, model, required=False):
    record_id = body_int(body, key, required=required, minimum=1)
    return get_visible(model, record_id) if record_id else request.env[model]


def body_list(body, key):
    value = body.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise _bad(f"{key} must be a list of objects")
    return value


def guest_vals(data):
    """Guest fields from the API's names to the model's (validated)."""
    if not isinstance(data, dict):
        raise _bad("guest must be an object")
    unknown = set(data) - GUEST_KEYS
    if unknown:
        raise _bad(f"Unknown guest fields: {', '.join(sorted(unknown))}")
    vals = {}
    for key in ("name", "phone", "email", "id_number"):
        if key in data:
            text = body_text(data, key)
            vals["hotel_id_number" if key == "id_number" else key] = text or False
    if "id_type" in data:
        vals["hotel_id_type"] = body_enum(data, "id_type", [code for code, _label in ID_TYPES]) or False
    if "nationality_id" in data:
        country = body_int(data, "nationality_id", minimum=1)
        if country and not request.env["res.country"].browse(country).exists():
            raise _bad("nationality_id is not a country")
        vals["hotel_nationality_id"] = country or False
    return vals


def _require_front_desk():
    if not request.env["hotel.reservation"].has_access("read"):
        raise AccessError(request.env._("Reservations are only open to Front Desk and managers."))


def _stay_range(date_from, date_to, max_nights):
    if not date_from or not date_to:
        raise _bad("date_from and date_to are required")
    if date_to <= date_from:
        raise _bad("date_to must be after date_from")
    if (date_to - date_from).days > max_nights:
        raise _bad(f"At most {max_nights} nights at a time")


def _query_property():
    property_id = query_int("property_id")
    if not property_id:
        raise _bad("property_id is required")
    return get_visible("hotel.property", property_id)


def _check_stay(arrival, departure):
    if departure <= arrival:
        raise ApiError(422, "validation_error", "A reservation covers at least one night: departure must be after arrival.")


def _default_plan(prop, night):
    plans = request.env["hotel.rate.plan"].search([("property_id", "=", prop.id)], order="sequence, id")
    return plans.filtered(lambda p: p._is_valid_on(night))[:1]


class HotelReservationsApi(http.Controller):

    # --- availability and tape chart -------------------------------------------------------------

    @http.route(f"{API}/availability", methods=["GET"], **ROUTE)
    @api_route
    def availability(self, **_query):
        _require_front_desk()
        prop = _query_property()
        date_from, date_to = query_date("date_from"), query_date("date_to")
        _stay_range(date_from, date_to, MAX_AVAILABILITY_NIGHTS)
        plan_id = query_int("rate_plan_id")
        plan = get_visible("hotel.rate.plan", plan_id) if plan_id else _default_plan(prop, date_from)
        if plan and plan.property_id != prop:
            raise _bad("The rate plan belongs to another property")

        room_types = request.env["hotel.room.type"].search([("property_id", "=", prop.id)])
        availability = prop._availability(date_from, date_to, room_types)
        payload = []
        for room_type in room_types:
            nights = []
            for night in availability[room_type.id]:
                price = None
                if plan:
                    try:
                        price = plan._get_night_price(room_type, night["date"])
                    except UserError:
                        price = None
                nights.append({**night, "date": night["date"].isoformat(), "price": price})
            prices = [n["price"] for n in nights]
            payload.append({
                "id": room_type.id, "code": room_type.code, "name": room_type.name,
                "max_adults": room_type.max_adults, "max_children": room_type.max_children,
                "available": min(n["available"] for n in nights) if nights else 0,
                "total_price": sum(prices) if prices and None not in prices else None,
                "nights": nights,
            })
        return json_response({
            "property_id": prop.id, "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
            "business_date": prop._business_date().isoformat(),
            "rate_plan": rate_plan_payload(plan) if plan else None,
            "room_types": payload,
        })

    @http.route(f"{API}/tape-chart", methods=["GET"], **ROUTE)
    @api_route
    def tape_chart(self, **_query):
        _require_front_desk()
        prop = _query_property()
        date_from, date_to = query_date("date_from"), query_date("date_to")
        _stay_range(date_from, date_to, MAX_TAPE_CHART_DAYS)

        rooms = request.env["hotel.room"].search([("property_id", "=", prop.id)], order=ROOM_ORDER)
        overlap = [("property_id", "=", prop.id), ("date_from", "<", date_to), ("date_to", ">", date_from)]
        lines = request.env["hotel.reservation.line"].search(overlap + [("holds_inventory", "=", True)])
        blocks = request.env["hotel.room.block"].search(overlap)
        room_types = rooms.room_type_id
        availability = prop._availability(date_from, date_to, room_types)

        def stay(line):
            reservation = line.reservation_id
            return {
                "kind": "stay", "line_id": line.id, "room_id": line.room_id.id or None,
                "room_type_id": line.room_type_id.id,
                "date_from": line.date_from.isoformat(), "date_to": line.date_to.isoformat(),
                "reservation": {"id": reservation.id, "name": reservation.name, "state": reservation.state,
                                "guest": reservation.partner_id.name, "adults": reservation.adults,
                                "children": reservation.children},
            }

        return json_response({
            "property_id": prop.id, "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
            "business_date": prop._business_date().isoformat(),
            "rooms": [{
                "id": room.id, "number": room.name, "housekeeping_state": room.housekeeping_state,
                "is_out_of_order": room.is_out_of_order,
                "floor": {"id": room.floor_id.id, "name": room.floor_id.name} if room.floor_id else None,
                "room_type": {"id": room.room_type_id.id, "code": room.room_type_id.code, "name": room.room_type_id.name},
            } for room in rooms],
            "segments": [stay(line) for line in lines if line.room_id] + [{
                "kind": "block", "block_id": block.id, "room_id": block.room_id.id,
                "date_from": block.date_from.isoformat(), "date_to": block.date_to.isoformat(), "reason": block.reason,
            } for block in blocks],
            "unassigned": [stay(line) for line in lines if not line.room_id],
            "availability": [{
                "room_type": {"id": room_type.id, "code": room_type.code, "name": room_type.name},
                "nights": [{**n, "date": n["date"].isoformat()} for n in availability[room_type.id]],
            } for room_type in room_types],
        })

    # --- reservations --------------------------------------------------------------------------

    @http.route(f"{API}/reservations", methods=["GET"], **ROUTE)
    @api_route
    def reservations(self, **_query):
        _require_front_desk()
        domain = []
        property_id = query_int("property_id")
        prop = get_visible("hotel.property", property_id) if property_id else None
        if prop:
            domain.append(("property_id", "=", prop.id))
        states = query_enum_list("state", [code for code, _label in STATES])
        if states:
            domain.append(("state", "in", states))
        date_from, date_to = query_date("date_from"), query_date("date_to")
        if date_from:
            domain.append(("departure_date", ">", date_from))
        if date_to:
            domain.append(("arrival_date", "<", date_to))
        view = request.httprequest.args.get("view") or None
        if view:
            if view not in RESERVATION_VIEWS:
                raise _bad(f"view must be one of: {', '.join(RESERVATION_VIEWS)}")
            if not prop:
                raise _bad("view needs property_id")
            today = prop._business_date()
            domain += {
                "arrivals": [("state", "=", "confirmed"), ("arrival_date", "<=", today), ("departure_date", ">", today)],
                "departures": [("state", "=", "checked_in"), ("departure_date", "<=", today)],
                "in_house": [("state", "=", "checked_in")],
            }[view]
        search = (request.httprequest.args.get("q") or "").strip()
        if search:
            domain += ["|", "|", "|", ("name", "ilike", search), ("partner_id.name", "ilike", search),
                       ("partner_id.phone", "ilike", search), ("external_ref", "ilike", search)]
        limit = min(query_int("limit") or 50, 200)
        offset_value = request.httprequest.args.get("offset")
        offset = int(offset_value) if offset_value and offset_value.isdigit() else 0
        Reservation = request.env["hotel.reservation"]
        order = "arrival_date, id" if view == "arrivals" else "arrival_date desc, id desc"
        found = Reservation.search(domain, order=order, limit=limit, offset=offset)
        return json_response({
            "reservations": [reservation_summary(r) for r in found],
            "total": Reservation.search_count(domain),
            "business_date": prop._business_date().isoformat() if prop else None,
        })

    @http.route(f"{API}/reservations/<int:reservation_id>", methods=["GET"], **ROUTE)
    @api_route
    def reservation(self, reservation_id, **_query):
        _require_front_desk()
        return json_response({"reservation": reservation_payload(get_visible("hotel.reservation", reservation_id))})

    @http.route(f"{API}/reservations", methods=["POST"], **ROUTE)
    @api_route
    def create_reservation(self, **_query):
        _require_front_desk()
        body = read_body()
        prop = body_record(body, "property_id", "hotel.property", required=True)
        partner = self._guest_from_body(body)
        lines = body_list(body, "lines")
        if not lines:
            raise _bad("lines must list at least one room")
        vals = {
            "property_id": prop.id,
            "partner_id": partner.id,
            "arrival_date": body_date(body, "arrival_date", required=True),
            "departure_date": body_date(body, "departure_date", required=True),
            "adults": body_int(body, "adults", minimum=1) or 1,
            "children": body_int(body, "children") or 0,
            "source": body_enum(body, "source", [code for code, _label in SOURCES]) or "phone",
            "line_ids": [Command.create(self._line_vals(prop, line)) for line in lines],
        }
        _check_stay(vals["arrival_date"], vals["departure_date"])
        plan = body_record(body, "rate_plan_id", "hotel.rate.plan") or _default_plan(prop, vals["arrival_date"])
        if not plan:
            raise ApiError(422, "validation_error", "No rate plan is valid for the arrival date")
        vals["rate_plan_id"] = plan.id
        vals.update(self._optional_vals(body))
        reservation = request.env["hotel.reservation"].create(vals)
        if body.get("confirm"):
            reservation.action_confirm()
        return json_response({"reservation": reservation_payload(reservation)}, status=201)

    @http.route(f"{API}/reservations/<int:reservation_id>", methods=["PATCH"], **ROUTE)
    @api_route
    def update_reservation(self, reservation_id, **_query):
        _require_front_desk()
        body = read_body()
        known = {"guest_id", "guest", "arrival_date", "departure_date", "adults", "children", "rate_plan_id", "source",
                 "external_ref", "agency_id", "notes", "add_lines", "remove_line_ids", "assign_rooms"}
        unknown = set(body) - known
        if unknown:
            raise _bad(f"Fields that cannot be changed here: {', '.join(sorted(unknown))}")
        if not body:
            raise _bad("Nothing to update")
        reservation = get_visible("hotel.reservation", reservation_id)
        prop = reservation.property_id
        if "guest" in body:
            reservation.partner_id._hotel_guest_update(guest_vals(body["guest"]))
        # Rooms first, then guests and dates, then removals: capacity is checked at every step.
        add = [Command.create(self._line_vals(prop, line)) for line in body_list(body, "add_lines")]
        if add:
            reservation.write({"line_ids": add})
        vals = self._optional_vals(body)
        for key in ("arrival_date", "departure_date"):
            if key in body:
                vals[key] = body_date(body, key, required=True)
        for key, minimum in (("adults", 1), ("children", 0)):
            if key in body:
                vals[key] = body_int(body, key, required=True, minimum=minimum)
        if "source" in body:
            vals["source"] = body_enum(body, "source", [code for code, _label in SOURCES])
        if "rate_plan_id" in body:
            vals["rate_plan_id"] = body_record(body, "rate_plan_id", "hotel.rate.plan", required=True).id
        if "guest_id" in body:
            vals["partner_id"] = body_record(body, "guest_id", "res.partner", required=True).id
        if "arrival_date" in vals or "departure_date" in vals:
            _check_stay(vals.get("arrival_date", reservation.arrival_date), vals.get("departure_date", reservation.departure_date))
        if vals:
            reservation.write(vals)
        remove = body.get("remove_line_ids") or []
        if not isinstance(remove, list) or not all(isinstance(i, int) for i in remove):
            raise _bad("remove_line_ids must be a list of ids")
        if remove:
            self._own_lines(reservation, remove).unlink()
        for item in body_list(body, "assign_rooms"):
            line = self._own_lines(reservation, [body_int(item, "line_id", required=True, minimum=1)])
            room = body_record(item, "room_id", "hotel.room")
            line.write({"room_id": room.id or False})
        return json_response({"reservation": reservation_payload(reservation)})

    @http.route(f"{API}/reservations/<int:reservation_id>/<string:action>", methods=["POST"], **ROUTE)
    @api_route
    def reservation_action(self, reservation_id, action, **_query):
        _require_front_desk()
        if action not in ACTIONS:
            raise ApiError(404, "not_found", "Unknown action")
        body = read_body()
        reservation = get_visible("hotel.reservation", reservation_id)
        if action == "confirm":
            reservation.action_confirm()
        elif action == "cancel":
            reservation.action_cancel(body_text(body, "reason") or None)
        elif action == "no-show":
            reservation.action_no_show()
        elif action == "reset-to-draft":
            reservation.action_reset_to_draft()
        elif action == "check-in":
            if "guest" in body:
                reservation.partner_id._hotel_guest_update(guest_vals(body["guest"]))
            rooms = {}
            for item in body_list(body, "rooms"):
                line = self._own_lines(reservation, [body_int(item, "line_id", required=True, minimum=1)])
                rooms[line] = body_record(item, "room_id", "hotel.room", required=True)
            reservation.action_check_in(rooms)
        elif action == "check-out":
            reservation.action_check_out()
        elif action == "move-room":
            line = self._own_lines(reservation, [body_int(body, "line_id", required=True, minimum=1)])
            room = body_record(body, "room_id", "hotel.room", required=True)
            reservation.action_move_room(line, room, body_date(body, "date", required=True))
        return json_response({"reservation": reservation_payload(reservation)})

    @http.route(f"{API}/reservations/<int:reservation_id>/room-options", methods=["GET"], **ROUTE)
    @api_route
    def room_options(self, reservation_id, **_query):
        _require_front_desk()
        reservation = get_visible("hotel.reservation", reservation_id)
        line = self._own_lines(reservation, [query_int("line_id") or 0])
        night = query_date("date")
        if night and not line.date_from <= night < line.date_to:
            raise _bad("date must be one of the line's nights")
        return json_response({"line_id": line.id, "rooms": [{
            "id": room.id, "number": room.name, "housekeeping_state": room.housekeeping_state,
            "is_out_of_order": room.is_out_of_order, "free": free,
            "floor": {"id": room.floor_id.id, "name": room.floor_id.name} if room.floor_id else None,
        } for room, free in line._room_options(night)]})

    # helpers

    @staticmethod
    def _own_lines(reservation, line_ids):
        lines = reservation.line_ids.filtered(lambda line: line.id in line_ids)
        if len(lines) != len(set(line_ids)):
            raise ApiError(404, "not_found", "Room line not found on this reservation")
        return lines

    @staticmethod
    def _line_vals(prop, line):
        room_type = body_record(line, "room_type_id", "hotel.room.type", required=True)
        if room_type.property_id != prop:
            raise _bad("room_type_id belongs to another property")
        vals = {"room_type_id": room_type.id}
        room = body_record(line, "room_id", "hotel.room")
        if room:
            vals["room_id"] = room.id
        return vals

    @staticmethod
    def _optional_vals(body):
        vals = {}
        if "external_ref" in body:
            vals["external_ref"] = body_text(body, "external_ref") or False
        if "notes" in body:
            vals["notes"] = body_text(body, "notes", NOTES_MAX) or False
        if "agency_id" in body:
            vals["agency_partner_id"] = body_record(body, "agency_id", "res.partner").id or False
        return vals

    @staticmethod
    def _guest_from_body(body):
        if body.get("guest_id"):
            return body_record(body, "guest_id", "res.partner", required=True)
        if "guest" in body:
            return request.env["res.partner"]._hotel_guest_create(guest_vals(body["guest"]))
        raise _bad("guest_id or guest is required")

    # --- guests ----------------------------------------------------------------------------------

    @http.route(f"{API}/guests", methods=["GET"], **ROUTE)
    @api_route
    def guests(self, **_query):
        _require_front_desk()
        search = (request.httprequest.args.get("q") or "").strip()
        if len(search) < 2:
            raise _bad("q needs at least 2 characters")
        partners = request.env["res.partner"].search([
            ("is_company", "=", False), "|", "|", ("name", "ilike", search), ("phone", "ilike", search),
            ("hotel_id_number", "ilike", search),
        ], limit=20, order="name")
        return json_response({"guests": [guest_payload(p, with_registration=True) for p in partners]})

    @http.route(f"{API}/guests", methods=["POST"], **ROUTE)
    @api_route
    def create_guest(self, **_query):
        _require_front_desk()
        partner = request.env["res.partner"]._hotel_guest_create(guest_vals(read_body()))
        return json_response({"guest": guest_payload(partner, with_registration=True)}, status=201)

    @http.route(f"{API}/guests/<int:guest_id>", methods=["PATCH"], **ROUTE)
    @api_route
    def update_guest(self, guest_id, **_query):
        _require_front_desk()
        partner = get_visible("res.partner", guest_id)
        partner._hotel_guest_update(guest_vals(read_body()))
        return json_response({"guest": guest_payload(partner, with_registration=True)})

    @http.route(f"{API}/countries", methods=["GET"], **ROUTE)
    @api_route
    def countries(self, **_query):
        """Nationalities for guest registration; Ethiopia is the default."""
        _require_front_desk()
        countries = request.env["res.country"].search([], order="name")
        ethiopia = request.env.ref("base.et", raise_if_not_found=False)
        return json_response({
            "countries": [{"id": c.id, "code": c.code, "name": c.name} for c in countries],
            "default_id": ethiopia.id if ethiopia else None,
        })

    @http.route(f"{API}/rate-plans", methods=["GET"], **ROUTE)
    @api_route
    def rate_plans(self, **_query):
        """Rate plans of a property; with `date`, only those valid on that night. Default first."""
        _require_front_desk()
        prop = _query_property()
        night = query_date("date")
        plans = request.env["hotel.rate.plan"].search([("property_id", "=", prop.id)], order="sequence, id")
        if night:
            plans = plans.filtered(lambda p: p._is_valid_on(night))
        return json_response({"rate_plans": [rate_plan_payload(p) for p in plans]})

    # --- out-of-order blocks (Housekeeping too) --------------------------------------------------

    @http.route(f"{API}/room-blocks", methods=["GET"], **ROUTE)
    @api_route
    def room_blocks(self, **_query):
        domain = []
        if query_int("property_id"):
            domain.append(("property_id", "=", get_visible("hotel.property", query_int("property_id")).id))
        if query_int("room_id"):
            domain.append(("room_id", "=", query_int("room_id")))
        date_from, date_to = query_date("date_from"), query_date("date_to")
        if date_from:
            domain.append(("date_to", ">", date_from))
        if date_to:
            domain.append(("date_from", "<", date_to))
        blocks = request.env["hotel.room.block"].search(domain, order="date_from, id", limit=500)
        return json_response({"blocks": [block_payload(b) for b in blocks]})

    @http.route(f"{API}/room-blocks", methods=["POST"], **ROUTE)
    @api_route
    def create_room_block(self, **_query):
        body = read_body()
        room = body_record(body, "room_id", "hotel.room", required=True)
        reason = body_text(body, "reason")
        if not reason:
            raise _bad("reason is required")
        date_from = body_date(body, "date_from", required=True)
        date_to = body_date(body, "date_to", required=True)
        if date_to <= date_from:
            raise _bad("date_to must be after date_from")
        block = request.env["hotel.room.block"].create({
            "room_id": room.id, "reason": reason, "date_from": date_from, "date_to": date_to,
        })
        return json_response({"block": block_payload(block)}, status=201)

    @http.route(f"{API}/room-blocks/<int:block_id>", methods=["PATCH"], **ROUTE)
    @api_route
    def update_room_block(self, block_id, **_query):
        body = read_body()
        unknown = set(body) - {"date_from", "date_to", "reason"}
        if unknown or not body:
            raise _bad("Only date_from, date_to and reason can be changed")
        block = get_visible("hotel.room.block", block_id)
        vals = {}
        for key in ("date_from", "date_to"):
            if key in body:
                vals[key] = body_date(body, key, required=True)
        if "reason" in body:
            vals["reason"] = body_text(body, "reason") or ""
        # Ending a block on its first day removes it (a block covers at least one night).
        if vals.get("date_to") and vals["date_to"] <= (vals.get("date_from") or block.date_from):
            block.unlink()
            return json_response({"block": None})
        block.write(vals)
        return json_response({"block": block_payload(block)})
