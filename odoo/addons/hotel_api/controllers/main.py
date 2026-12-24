"""Hotel API v1.

Every call names its tenant with the `X-Odoo-Database` header (see hotel_tenant).
Login returns a short-lived Odoo API key; later calls send it as
`Authorization: Bearer <token>` and run with that user's normal access rights.
Responses are JSON; errors are `{"error": {"code": ..., "message": ...}}`.
"""

from datetime import timedelta

from odoo import fields, http, release
from odoo.addons.base.models.res_users import INDEX_SIZE
from odoo.exceptions import AccessDenied
from odoo.http import request

from .common import API, error_response, json_response, read_body, ApiError

TOKEN_HOURS = 12
TOKEN_NAME_PREFIX = "hotel-web"

# Hotel roles, most powerful first; implied groups are included (a manager is also front_desk).
HOTEL_ROLES = [
    ("owner", "hotel_base.group_hotel_owner"),
    ("manager", "hotel_base.group_hotel_manager"),
    ("front_desk", "hotel_base.group_hotel_front_desk"),
    ("housekeeping", "hotel_base.group_hotel_housekeeping"),
]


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
        "roles": [role for role, group in HOTEL_ROLES if user.has_group(group)],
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
            return error_response("tenant_not_found", "Unknown or missing tenant", 404)
        # Public branding for the login page: the main company's name only.
        company = request.env["res.company"].sudo().search([], order="id", limit=1)
        return json_response({
            "status": "ok",
            "tenant": request.db,
            "odoo": release.version,
            "hotel": {"name": company.name},
        })

    @http.route(f"{API}/auth/login", type="http", auth="none", methods=["POST"], csrf=False, save_session=False)
    def login(self):
        if not request.db:
            return error_response("tenant_not_found", "Unknown or missing tenant", 404)
        try:
            body = read_body()
        except ApiError as exc:
            return error_response(exc.code, exc.message, exc.status)
        login, password = body.get("login"), body.get("password")
        if not login or not password:
            return error_response("bad_request", "login and password are required", 400)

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
            return error_response("invalid_credentials", "Wrong login or password", 401)

        user = env["res.users"].sudo().browse(auth_info["uid"])
        expires_at = fields.Datetime.now() + timedelta(hours=TOKEN_HOURS)
        # sudo: lets us set the expiry ourselves; with_user: the key belongs to this user
        token = env["res.users.apikeys"].with_user(user).sudo()._generate(
            None, f"{TOKEN_NAME_PREFIX} {fields.Datetime.now()}", expires_at
        )
        return json_response({
            "token": token,
            "expires_at": fields.Datetime.to_string(expires_at),
            "tenant": request.db,
            "user": _user_payload(user),
        })

    @http.route(f"{API}/me", type="http", auth="bearer", methods=["GET"], csrf=False, save_session=False)
    def me(self):
        return json_response({"tenant": request.db, "user": _user_payload(request.env.user)})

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
        return json_response({"status": "logged_out"})
