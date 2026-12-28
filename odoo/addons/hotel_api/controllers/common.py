"""Helpers shared by every hotel_api controller.

Errors are always JSON: {"error": {"code": ..., "message": ...}}.
"""

import functools
import json
import logging
from datetime import date

import psycopg2.errors

from odoo.addons.hotel_folio.models.exceptions import FolioUnsettledError
from odoo.addons.hotel_reservation.models.exceptions import NoAvailabilityError, RoomUnavailableError
from odoo.exceptions import AccessError, MissingError, UserError, ValidationError
from odoo.http import request
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

_logger = logging.getLogger(__name__)

API = "/hotel/api/v1"


class ApiError(Exception):
    """Raise from a route to return a JSON error with this status and code."""

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def json_response(data, status=200):
    return request.make_json_response(data, status=status)


def error_response(code, message, status, **extra):
    return json_response({"error": {"code": code, "message": message, **extra}}, status=status)


def _exception_message(exc):
    return exc.args[0] if exc.args else str(exc)


def api_route(func):
    """Turn exceptions raised by a route into JSON errors.

    Put it *under* @http.route. On any error the transaction is rolled back: the route
    returns a normal response, so Odoo would otherwise commit half-done writes.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            response = func(*args, **kwargs)
            # Write now, inside the try: a database error (e.g. a room taken by a concurrent request)
            # must become a JSON error, not surface after the response was built.
            request.env.flush_all()
            return response
        except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY:
            # Odoo retries the whole request with a fresh snapshot (hotel.room.type._lock_inventory).
            raise
        except ApiError as exc:
            request.env.cr.rollback()
            return error_response(exc.code, exc.message, exc.status)
        except RoomUnavailableError as exc:
            request.env.cr.rollback()
            return error_response("room_unavailable", _exception_message(exc), 409)
        except NoAvailabilityError as exc:
            request.env.cr.rollback()
            return error_response("no_availability", _exception_message(exc), 409)
        except FolioUnsettledError as exc:
            # Check-out (or a master invoice) refused: tell the front desk which folio and how much.
            request.env.cr.rollback()
            return error_response("folio_unsettled", _exception_message(exc), 409,
                                  folio_id=exc.folio_id, balance=exc.balance)
        except psycopg2.errors.ExclusionViolation:
            request.env.cr.rollback()
            return error_response("room_unavailable", "The room is already taken for some of these nights.", 409)
        except psycopg2.IntegrityError as exc:
            # A database constraint (CHECK, UNIQUE, NOT NULL) the route didn't validate itself.
            request.env.cr.rollback()
            return error_response("validation_error", f"Invalid data ({exc.diag.constraint_name or exc.pgcode})", 422)
        except MissingError:
            request.env.cr.rollback()
            return error_response("not_found", "Record not found", 404)
        except AccessError as exc:
            request.env.cr.rollback()
            return error_response("forbidden", _exception_message(exc), 403)
        except (ValidationError, UserError) as exc:
            request.env.cr.rollback()
            return error_response("validation_error", _exception_message(exc), 422)
        except Exception:
            request.env.cr.rollback()
            _logger.exception("Unhandled error in %s", request.httprequest.path)
            return error_response("internal_error", "Unexpected server error", 500)

    return wrapper


def read_body():
    """The request body as a dict; ApiError(400) if it is not a JSON object."""
    raw = request.httprequest.get_data(cache=False) or b"{}"
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise ApiError(400, "bad_request", "Body must be a JSON object")
    return body


# Query-string parsing. Every helper returns None when the parameter is absent or empty.

def query_int(name):
    value = request.httprequest.args.get(name)
    if value in (None, ""):
        return None
    try:
        number = int(value)
    except ValueError:
        number = 0
    if number <= 0:
        raise ApiError(400, "bad_request", f"{name} must be a positive integer")
    return number


def query_bool(name):
    value = request.httprequest.args.get(name)
    if value in (None, ""):
        return None
    if value.lower() in ("true", "1"):
        return True
    if value.lower() in ("false", "0"):
        return False
    raise ApiError(400, "bad_request", f"{name} must be true or false")


def query_date(name):
    value = request.httprequest.args.get(name)
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ApiError(400, "bad_request", f"{name} must be a date (YYYY-MM-DD)") from None


def query_enum_list(name, allowed):
    value = request.httprequest.args.get(name)
    if value in (None, ""):
        return None
    items = [item.strip() for item in value.split(",") if item.strip()]
    invalid = [item for item in items if item not in allowed]
    if invalid or not items:
        raise ApiError(400, "bad_request", f"{name} must be a comma-separated list of: {', '.join(allowed)}")
    return items


def get_visible(model, record_id):
    """The record if the current user can see it (record rules applied), else ApiError(404).

    search() rather than browse().exists(): exists() ignores record rules, so a record of
    another company would then fail later with 403 and reveal that it exists.
    """
    record = request.env[model].search([("id", "=", record_id)], limit=1)
    if not record:
        raise ApiError(404, "not_found", "Record not found")
    return record
