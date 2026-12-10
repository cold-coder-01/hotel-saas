"""Hotel API v1.

Every call names its tenant with the `X-Odoo-Database` header (see hotel_tenant).
Login returns a short-lived Odoo API key; later calls send it as
`Authorization: Bearer <token>` and run with that user's normal access rights.
Responses are JSON; errors are `{"error": {"code": ..., "message": ...}}`.
"""

import json
from datetime import timedelta

from odoo import fields, http, release
from odoo.addons.base.models.res_users import INDEX_SIZE
from odoo.exceptions import AccessDenied
from odoo.http import request

API = "/hotel/api/v1"
TOKEN_HOURS = 12
TOKEN_NAME_PREFIX = "hotel-web"


def _json(data, status=200):
    return request.make_json_response(data, status=status)


def _error(code, message, status):
    return _json({"error": {"code": code, "message": message}}, status=status)


def _read_body():
    raw = request.httprequest.get_data(cache=False) or b"{}"
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _bearer_token():
    header = request.httprequest.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def _user_payload(user):
    company = user.company_id
    return {
        "id": user.id,
        "name": user.name,
        "login": user.login,
        "email": user.email or None,
        "lang": user.lang,
        "tz": user.tz or None,
        "is_admin": user.has_group("base.group_system"),
        "company": {
            "id": company.id,
            "name": company.name,
            "currency": company.currency_id.name,
        },
    }


class HotelApi(http.Controller):

    @http.route(f"{API}/health", type="http", auth="none", methods=["GET"], csrf=False, save_session=False)
    def health(self):
        if not request.db:
            return _error("tenant_not_found", "Unknown or missing tenant", 404)
        # Public branding for the login page: the main company's name only.
        company = request.env["res.company"].sudo().search([], order="id", limit=1)
        return _json({
            "status": "ok",
            "tenant": request.db,
            "odoo": release.version,
            "hotel": {"name": company.name},
        })

    @http.route(f"{API}/auth/login", type="http", auth="none", methods=["POST"], csrf=False, save_session=False)
    def login(self):
        if not request.db:
            return _error("tenant_not_found", "Unknown or missing tenant", 404)
        body = _read_body()
        if body is None:
            return _error("bad_request", "Body must be a JSON object", 400)
        login, password = body.get("login"), body.get("password")
        if not login or not password:
            return _error("bad_request", "login and password are required", 400)

        env = request.env(user=None, su=False)
        credential = {"login": login, "password": password, "type": "password"}
        user_agent_env = {
            "interactive": False,
            "base_location": request.httprequest.url_root.rstrip("/"),
            "HTTP_HOST": request.httprequest.environ.get("HTTP_HOST", ""),
            "REMOTE_ADDR": request.httprequest.environ.get("REMOTE_ADDR", ""),
        }
        try:
            auth_info = env["res.users"].authenticate(credential, user_agent_env)
        except AccessDenied:
            return _error("invalid_credentials", "Wrong login or password", 401)

        user = env["res.users"].sudo().browse(auth_info["uid"])
        expires_at = fields.Datetime.now() + timedelta(hours=TOKEN_HOURS)
        # sudo: lets us set the expiry ourselves; with_user: the key belongs to this user
        token = env["res.users.apikeys"].with_user(user).sudo()._generate(
            None, f"{TOKEN_NAME_PREFIX} {fields.Datetime.now()}", expires_at
        )
        return _json({
            "token": token,
            "expires_at": fields.Datetime.to_string(expires_at),
            "tenant": request.db,
            "user": _user_payload(user),
        })

    @http.route(f"{API}/me", type="http", auth="bearer", methods=["GET"], csrf=False, save_session=False)
    def me(self):
        return _json({"tenant": request.db, "user": _user_payload(request.env.user)})

    @http.route(f"{API}/auth/logout", type="http", auth="bearer", methods=["POST"], csrf=False, save_session=False)
    def logout(self):
        token = _bearer_token()
        request.env.cr.execute(
            """
            DELETE FROM res_users_apikeys
             WHERE user_id = %s AND index = %s AND name LIKE %s
            """,
            [request.env.uid, token[:INDEX_SIZE], f"{TOKEN_NAME_PREFIX} %"],
        )
        request.env.registry.clear_cache()
        return _json({"status": "logged_out"})
