from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

ID_TYPES = [
    ("fayda", "Fayda national ID"),
    ("kebele", "Kebele ID"),
    ("passport", "Passport"),
    ("driving_licence", "Driver's licence"),
]
GUEST_FIELDS = frozenset({"name", "phone", "email", "hotel_nationality_id", "hotel_id_type", "hotel_id_number"})
FRONT_DESK = "hotel_base.group_hotel_front_desk"


class ResPartner(models.Model):
    """Guest registration (nationality, ID document). Front Desk and above only: the fields carry
    groups=, so Housekeeping can neither read them nor get them from the API. Required at check-in,
    not at booking."""

    _inherit = "res.partner"

    hotel_nationality_id = fields.Many2one("res.country", string="Nationality", groups=FRONT_DESK)
    hotel_id_type = fields.Selection(ID_TYPES, string="ID Type", groups=FRONT_DESK)
    hotel_id_number = fields.Char(string="ID Number", groups=FRONT_DESK)

    def _hotel_registration_missing(self):
        """Labels of the registration fields still empty (sudo: also works when called from trusted code)."""
        self.ensure_one()
        partner = self.sudo()
        missing = []
        if not partner.hotel_nationality_id:
            missing.append(self.env._("nationality"))
        if not partner.hotel_id_type:
            missing.append(self.env._("ID type"))
        if not (partner.hotel_id_number or "").strip():
            missing.append(self.env._("ID number"))
        return missing

    # Staff only read contacts (base.group_user). Front Desk creates and edits guests through these two
    # methods, limited to the guest fields; partner managers keep using the normal contact form.

    @api.model
    def _hotel_guest_vals(self, vals):
        unknown = set(vals) - GUEST_FIELDS
        if unknown:
            raise ValidationError(self.env._("These guest fields can't be set here: %(fields)s", fields=", ".join(sorted(unknown))))
        vals = {key: (value.strip() if isinstance(value, str) else value) for key, value in vals.items()}
        if "name" in vals and not vals["name"]:
            raise ValidationError(self.env._("The guest needs a name."))
        return vals

    def _hotel_check_front_desk(self):
        if not (self.env.su or self.env.user.has_group(FRONT_DESK)):
            raise AccessError(self.env._("Only Front Desk can register guests."))

    @api.model
    def _hotel_guest_create(self, vals):
        self._hotel_check_front_desk()
        vals = self._hotel_guest_vals(vals)
        if not vals.get("name"):
            raise ValidationError(self.env._("The guest needs a name."))
        vals.setdefault("hotel_nationality_id", self.env.ref("base.et").id)
        return self.sudo().create({**vals, "type": "contact"}).with_env(self.env)

    def _hotel_guest_update(self, vals):
        self._hotel_check_front_desk()
        vals = self._hotel_guest_vals(vals)
        # Only people booked as guests, never companies or users' own contacts.
        if self.sudo().filtered(lambda p: p.is_company or p.user_ids):
            raise AccessError(self.env._("Only guest contacts can be edited here."))
        self.sudo().write(vals)
        return True
