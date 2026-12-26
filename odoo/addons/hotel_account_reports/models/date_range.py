from datetime import date

from odoo import api, fields, models

# Hamle 1 (Ethiopian new fiscal year) is always 8 July in the Gregorian calendar.
FY_START = (7, 8)


def fiscal_year_bounds(start_year):
    """(name, start, end) of the fiscal year starting 8 July `start_year`,
    e.g. 2026 -> ("FY 2026/27 (2019 EFY)", 2026-07-08, 2027-07-07)."""
    end_year = start_year + 1
    name = f"FY {start_year}/{str(end_year)[2:]} ({end_year - 8} EFY)"
    return name, date(start_year, *FY_START), date(end_year, 7, 7)


def fiscal_year_start_year(day):
    """Gregorian year in which the fiscal year covering `day` starts."""
    return day.year if (day.month, day.day) >= FY_START else day.year - 1


class DateRange(models.Model):
    _inherit = "date.range"

    @api.model
    def _cron_create_next_fiscal_year(self):
        """Yearly job: make sure the current and the next fiscal year have a "Fiscal year" date
        range (shared by all companies, like the ranges in data/date_range_data.xml). A year that
        already has a range of that type overlapping it is left alone, so the job is idempotent and
        never fights ranges an accountant created by hand. Returns the ranges it created."""
        fy_type = self.env.ref("hotel_account_reports.date_range_type_fiscal_year", raise_if_not_found=False)
        if not fy_type:
            return self.browse()
        start_year = fiscal_year_start_year(fields.Date.context_today(self))
        created = self.browse()
        for year in (start_year, start_year + 1):
            name, start, end = fiscal_year_bounds(year)
            if self.with_context(active_test=False).search_count([
                ("type_id", "=", fy_type.id), ("date_start", "<=", end), ("date_end", ">=", start),
            ]):
                continue
            created |= self.create({
                "name": name, "type_id": fy_type.id, "date_start": start, "date_end": end, "company_id": False,
            })
        return created
