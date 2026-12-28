from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    hotel_city_ledger = fields.Boolean(
        string="City Ledger", company_dependent=True,
        help="Companies with a credit agreement: their folios are invoiced at check-out and stay open on the "
             "City ledger receivable instead of being paid at the front desk.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        partners = super().create(vals_list)
        partners.filtered("hotel_city_ledger")._hotel_sync_city_ledger_account()
        return partners

    def write(self, vals):
        result = super().write(vals)
        if "hotel_city_ledger" in vals:
            self._hotel_sync_city_ledger_account()
        return result

    def _hotel_sync_city_ledger_account(self):
        """City-ledger companies owe on the City ledger account; others go back to the default receivable."""
        company = self.env.company.sudo()
        city_ledger = company.hotel_city_ledger_account_id
        if not city_ledger:
            return
        default = self.env["res.partner"].with_company(company)._fields["property_account_receivable_id"] \
            .get_company_dependent_fallback(self.env["res.partner"].with_company(company))
        for partner in self.sudo().with_company(company):
            if partner.hotel_city_ledger:
                partner.property_account_receivable_id = city_ledger
            elif partner.property_account_receivable_id == city_ledger and default:
                partner.property_account_receivable_id = default
