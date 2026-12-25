"""Open the OCA General Ledger and Trial Balance on the fiscal year covering today.

OCA's own General Ledger default assumes a calendar fiscal year (its start date is empty from
8 July to 31 December with ours), and the Trial Balance has no date default at all. Only the
defaults change here; the OCA code itself is untouched (decision 24).

Open Items and Aged Partner Balance are left alone on purpose: they have no date range, their
"as of" date already defaults to today, and their optional start date drops older entries, so
a fiscal-year start there would hide unpaid invoices from earlier years.
"""

from odoo import api, fields, models

FISCAL_YEAR_FIELDS = ("date_range_id", "date_from", "date_to")


def fiscal_year_covering(env, company, day):
    """The "Fiscal year" date range covering `day` for `company` (a company-specific range wins
    over a shared one), or an empty recordset."""
    fy_type = env.ref("hotel_account_reports.date_range_type_fiscal_year", raise_if_not_found=False)
    if not fy_type:
        return env["date.range"]
    ranges = env["date.range"].search([
        ("type_id", "=", fy_type.id),
        ("date_start", "<=", day),
        ("date_end", ">=", day),
        ("company_id", "in", [company.id, False]),
    ])
    return ranges.filtered("company_id")[:1] or ranges[:1]


class FiscalYearDefaultMixin(models.AbstractModel):
    _name = "hotel.fiscal.year.default.mixin"
    _description = "Report wizard defaulting to the current fiscal year"

    @api.model
    def _hotel_fiscal_year_defaults(self, res, fields_list):
        """Fill date_range_id, date_from and date_to with the fiscal year covering today, unless
        the caller passed any of them in the context (e.g. a link that opens a given period)."""
        if "date_range_id" not in fields_list:
            return res
        if any(f"default_{name}" in self.env.context for name in FISCAL_YEAR_FIELDS):
            return res
        company = self.env["res.company"].browse(res.get("company_id")) or self.env.company
        fy = fiscal_year_covering(self.env, company, fields.Date.context_today(self))
        if fy:
            # The same values as picking the range in the wizard (onchange_date_range_id).
            res["date_range_id"] = fy.id
            if "date_from" in fields_list:
                res["date_from"] = fy.date_start
            if "date_to" in fields_list:
                res["date_to"] = fy.date_end
        return res


class GeneralLedgerReportWizard(models.TransientModel):
    _name = "general.ledger.report.wizard"
    _inherit = ["general.ledger.report.wizard", "hotel.fiscal.year.default.mixin"]

    @api.model
    def default_get(self, fields_list):
        return self._hotel_fiscal_year_defaults(super().default_get(fields_list), fields_list)


class TrialBalanceReportWizard(models.TransientModel):
    _name = "trial.balance.report.wizard"
    _inherit = ["trial.balance.report.wizard", "hotel.fiscal.year.default.mixin"]

    @api.model
    def default_get(self, fields_list):
        return self._hotel_fiscal_year_defaults(super().default_get(fields_list), fields_list)
