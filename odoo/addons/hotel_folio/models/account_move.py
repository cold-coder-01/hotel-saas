from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    hotel_folio_id = fields.Many2one("hotel.folio", string="Folio", index="btree_not_null", copy=False, readonly=True)
