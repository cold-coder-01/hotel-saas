"""Properties, rooms and room types.

Routes run as the calling user: record rules (multi-company) and the room field
whitelist of hotel_base apply as they do in the back office.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from .common import (
    API, ApiError, api_route, get_visible, json_response, query_bool, query_date, query_enum_list, query_int,
    read_body,
)
from .serializers import property_payload, rate_plan_payload, room_payload, room_type_payload

HOUSEKEEPING_STATES = ("dirty", "clean", "inspected")
ROOM_PATCH_FIELDS = {"housekeeping_state", "is_out_of_order", "out_of_order_reason", "out_of_order_until"}
REASON_MAX_LENGTH = 200
ROOM_ORDER = "property_id, floor_id, sequence, name"

ROUTE = {"type": "http", "auth": "bearer", "csrf": False, "save_session": False}


class HotelRoomsApi(http.Controller):

    @http.route(f"{API}/properties", methods=["GET"], **ROUTE)
    @api_route
    def properties(self, **_query):
        properties = request.env["hotel.property"].search([])
        return json_response({"properties": [property_payload(p) for p in properties]})

    @http.route(f"{API}/rooms", methods=["GET"], **ROUTE)
    @api_route
    def rooms(self, **_query):  # query string parsed (and validated) by the query_* helpers
        scope = []  # property / floor / room type: also used for the counts
        for param, field in (("property_id", "property_id"), ("floor_id", "floor_id"), ("room_type_id", "room_type_id")):
            value = query_int(param)
            if value:
                scope.append((field, "=", value))
        state_filter = []
        states = query_enum_list("housekeeping_state", HOUSEKEEPING_STATES)
        if states:
            state_filter.append(("housekeeping_state", "in", states))
        out_of_order = query_bool("out_of_order")
        if out_of_order is not None:
            state_filter.append(("is_out_of_order", "=", out_of_order))

        Room = request.env["hotel.room"]
        rooms = Room.search(scope + state_filter, order=ROOM_ORDER)
        occupancy = rooms._occupancy_status()
        return json_response({
            "rooms": [room_payload(room, occupancy[room.id]) for room in rooms],
            "counts": self._status_counts(Room, scope),
        })

    @staticmethod
    def _status_counts(Room, scope):
        """Rooms per display status, ignoring the state filters, so filter chips keep their totals."""
        counts = dict.fromkeys(("total", "inspected", "clean", "dirty", "out_of_order"), 0)
        for state, out_of_order, count in Room._read_group(scope, ["housekeeping_state", "is_out_of_order"], ["__count"]):
            counts["out_of_order" if out_of_order else state] += count
            counts["total"] += count
        return counts

    @http.route(f"{API}/room-types", methods=["GET"], **ROUTE)
    @api_route
    def room_types(self, **_query):
        property_id = query_int("property_id")
        rate_plan_id = query_int("rate_plan_id")
        if not property_id and not rate_plan_id:
            raise ApiError(400, "bad_request", "property_id or rate_plan_id is required")

        can_read_plans = request.env["hotel.rate.plan"].has_access("read")
        plan = request.env["hotel.rate.plan"]
        if rate_plan_id:
            if not can_read_plans:
                raise AccessError(request.env._("You are not allowed to read rate plans."))
            plan = get_visible("hotel.rate.plan", rate_plan_id)
        prop = get_visible("hotel.property", property_id) if property_id else plan.property_id
        if plan and plan.property_id != prop:
            raise ApiError(400, "bad_request", "The rate plan belongs to another property")

        night = query_date("date") or datetime.now(ZoneInfo(prop.tz)).date()
        if plan and not plan._is_valid_on(night):
            raise ApiError(422, "rate_plan_not_valid", f"Rate plan {plan.code} is not valid on {night}")
        if not plan and can_read_plans:
            candidates = plan.search([("property_id", "=", prop.id)], order="sequence, id")
            plan = candidates.filtered(lambda p: p._is_valid_on(night))[:1]

        payload = []
        for room_type in request.env["hotel.room.type"].search([("property_id", "=", prop.id)]):
            rate = None
            if plan:
                try:
                    rate = plan._get_night_price(room_type, night)
                except UserError:
                    rate = None  # no price line for this room type
            payload.append(room_type_payload(room_type, rate))

        return json_response({
            "date": night.isoformat(),
            "is_weekend": prop._is_weekend_night(night),
            "rate_plan": rate_plan_payload(plan) if plan else None,
            "room_types": payload,
        })

    @http.route(f"{API}/rooms/<int:room_id>", methods=["PATCH"], **ROUTE)
    @api_route
    def update_room(self, room_id, **_query):
        vals = self._room_patch_vals(read_body())
        room = get_visible("hotel.room", room_id)
        room.write(vals)
        return json_response({"room": room_payload(room, room._occupancy_status()[room.id])})

    @staticmethod
    def _room_patch_vals(body):
        if not body:
            raise ApiError(400, "bad_request", "Nothing to update")
        unknown = set(body) - ROOM_PATCH_FIELDS
        if unknown:
            raise ApiError(400, "bad_request", f"Fields that cannot be changed here: {', '.join(sorted(unknown))}")
        vals = {}
        if "housekeeping_state" in body:
            if body["housekeeping_state"] not in HOUSEKEEPING_STATES:
                raise ApiError(400, "bad_request", f"housekeeping_state must be one of: {', '.join(HOUSEKEEPING_STATES)}")
            vals["housekeeping_state"] = body["housekeeping_state"]
        if "is_out_of_order" in body:
            if not isinstance(body["is_out_of_order"], bool):
                raise ApiError(400, "bad_request", "is_out_of_order must be true or false")
            vals["is_out_of_order"] = body["is_out_of_order"]
        if "out_of_order_reason" in body:
            reason = body["out_of_order_reason"]
            if reason is not None and not isinstance(reason, str):
                raise ApiError(400, "bad_request", "out_of_order_reason must be a string or null")
            reason = (reason or "").strip()
            if len(reason) > REASON_MAX_LENGTH:
                raise ApiError(400, "bad_request", f"out_of_order_reason is limited to {REASON_MAX_LENGTH} characters")
            vals["out_of_order_reason"] = reason or False
        if "out_of_order_until" in body:
            until = body["out_of_order_until"]
            try:
                vals["out_of_order_until"] = date.fromisoformat(until) if until is not None else False
            except (TypeError, ValueError):
                raise ApiError(400, "bad_request", "out_of_order_until must be a date (YYYY-MM-DD) or null") from None
        return vals
