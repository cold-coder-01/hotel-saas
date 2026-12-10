"""Tenant gateway.

Odoo picks a request's database with `dbfilter` (here ``^%d$``: the first label of
the Host header). That works for browsers on ``grandhotel.app.et`` but not for the
Next.js server, which calls Odoo on an internal host such as ``odoo:8069``.

Odoo 19 already accepts an ``X-Odoo-Database`` header, but still runs it through
``dbfilter`` against the internal host, so it is rejected. This module patches
``odoo.http.db_filter``: when a request carries the gateway secret
(``X-Hotel-Gateway-Key`` equal to ``hotel_gateway_key`` in odoo.conf), the database
named in ``X-Odoo-Database`` is accepted on its own. Every other request falls back to
the normal subdomain filter.

Never expose the gateway secret to browsers; the public proxy must strip both headers.
"""

import hmac
import logging

from odoo import http
from odoo.tools import config

_logger = logging.getLogger(__name__)

GATEWAY_KEY_HEADER = "X-Hotel-Gateway-Key"
DATABASE_HEADER = "X-Odoo-Database"
# Databases a gateway request may never open.
BLOCKED_DATABASES = {"postgres", "template0", "template1", "hotel_template", "saas_control"}

_original_db_filter = http.db_filter


def _gateway_database():
    """Return the database requested by a trusted gateway call, else None."""
    secret = config.get("hotel_gateway_key")
    if not secret:
        return None
    try:
        headers = http.request.httprequest.headers
    except (RuntimeError, AttributeError):
        return None  # not inside an HTTP request (cron, shell, server start)
    given = headers.get(GATEWAY_KEY_HEADER)
    dbname = headers.get(DATABASE_HEADER)
    if not given or not dbname:
        return None
    if not hmac.compare_digest(given.encode(), str(secret).encode()):
        _logger.warning("Rejected gateway call with a wrong %s", GATEWAY_KEY_HEADER)
        return None
    if dbname in BLOCKED_DATABASES:
        return None
    return dbname


def db_filter(dbs, host=None):
    dbname = _gateway_database()
    if dbname is not None:
        return [db for db in dbs if db == dbname]
    return _original_db_filter(dbs, host)


def post_load():
    http.db_filter = db_filter
    if config.get("hotel_gateway_key"):
        _logger.info("Hotel tenant gateway enabled")
    else:
        _logger.warning("hotel_gateway_key is not set: gateway tenant selection is disabled")
