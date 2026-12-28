#!/usr/bin/env python3
"""Ethiopian company setup for the hotel template, run by create_template.sh in two passes.

    prepare <db>   before account is installed: country Ethiopia, currency ETB
                   (the chart of accounts is chosen from the country, and the currency
                   is hard to change once accounting exists)
    finalize <db>  after the modules: make sure the Ethiopian chart is loaded, correct six l10n_et
                   account types, set the fiscal year end (Sene 30 = 7 July), then check everything
                   (company, taxes, accounts, OCA modules, MIS reports); exit 1 on any problem
"""

import argparse
import sys

from odoo import api, fields
from odoo.fields import Command
from odoo.modules.registry import Registry
from odoo.tools import config

CHART = "et"
FISCAL_YEAR_END = (7, "7")  # day, month: Sene 30 = 7 July
VAT_RATE = 15.0
# l10n_et ships these with the asset/liability side swapped (receivables typed as liabilities and
# payables as assets); without the fix, VAT payable shows as a negative current asset.
ACCOUNT_TYPES = {
    "2212": "asset_current",      # VAT Receivable on Purchases
    "2213": "asset_current",      # Withholding Receivable on Sales
    "2214": "asset_current",      # VAT Withholding Receivable on Sales
    "3006": "liability_current",  # Withholding Payable
    "3007": "liability_current",  # VAT Payable
    "3008": "liability_current",  # Federal Income Tax
}
MODULES = [
    "account", "l10n_et", "hotel_base", "hotel_reservation", "hotel_folio", "hotel_api", "hotel_account_reports",
    # OCA (odoo/oca-addons), unmodified
    "account_financial_report", "account_tax_balance", "mis_builder", "report_xlsx", "date_range",
]
EXPENSE_TYPES = ("expense", "expense_depreciation", "expense_direct_cost")
PL_KPIS = {"rev", "cos", "gross", "other_inc", "staff", "opex", "dep", "fin", "other_exp", "exp_total", "net", "exp_all"}
PL_EXPENSE_LINES = ("cos", "staff", "opex", "dep", "fin")  # everything else falls into other_exp
BS_KPIS = {"ca", "nca", "assets", "cl", "ncl", "liabilities", "capital", "earnings", "equity", "liab_equity", "check"}


def prepare(env):
    company = env.ref("base.main_company")
    etb = env.ref("base.ETB")
    etb.active = True
    company.write({"country_id": env.ref("base.et").id, "currency_id": etb.id})
    print(f"Prepared {company.name}: country {company.country_id.code}, currency {company.currency_id.name}")


def finalize(env):
    company = env.ref("base.main_company")
    if not company.chart_template:
        env["account.chart.template"].try_loading(CHART, company, install_demo=False)
    for code, account_type in ACCOUNT_TYPES.items():
        account = _account(env, company, code)
        if account and account.account_type != account_type:
            account.account_type = account_type
    day, month = FISCAL_YEAR_END
    # Round taxes per line: receipts, folios and invoices then agree line by line (decision 46).
    company.write({"fiscalyear_last_day": day, "fiscalyear_last_month": month,
                   "tax_calculation_rounding_method": "round_per_line"})
    if hasattr(company, "_hotel_folio_setup"):
        company._hotel_folio_setup()  # idempotent; also run by hotel_folio's install hook
    # The template admin is the hotel's accountant: full accounting features (journal entries, OCA and MIS
    # reports). The Invoicing groups alone don't show those menus in Community.
    admin = env.ref("base.user_admin")
    accountant = env.ref("account.group_account_user")
    if accountant not in admin.group_ids:
        admin.write({"group_ids": [Command.link(accountant.id)]})
    problems = check(env, company)
    for problem in problems:
        print(f"CHECK FAILED: {problem}", file=sys.stderr)
    if problems:
        sys.exit(1)
    print(
        f"Template OK: chart {company.chart_template}, {company.currency_id.name}, "
        f"fiscal year ends {company.fiscalyear_last_day}/{company.fiscalyear_last_month}, "
        f"sale tax {company.account_sale_tax_id.name}, purchase tax {company.account_purchase_tax_id.name}, "
        f"{len(ACCOUNT_TYPES)} account types corrected, {len(MODULES)} modules, MIS P&L + balance sheet, "
        f"ledger/trial balance open on the current fiscal year, room exclusion constraint, "
        f"folio taxes (service charge 10% + VAT), 5 payment journals, rounding per line"
    )


def _account(env, company, code):
    """The company's account from l10n_et template account `code` (the chart pads codes to 6 digits:
    2212 -> 221200), found by its template xml id so padding or renumbering doesn't matter."""
    return env.ref(f"account.{company.id}_l10n_et{code}", raise_if_not_found=False) or env["account.account"]


def check(env, company):
    problems = []

    def expect(label, actual, expected):
        if actual != expected:
            problems.append(f"{label}: expected {expected!r}, got {actual!r}")

    expect("chart template", company.chart_template, CHART)
    expect("country", company.country_id.code, "ET")
    expect("fiscal country", company.account_fiscal_country_id.code, "ET")
    expect("currency", company.currency_id.name, "ETB")
    expect("fiscal year last day", company.fiscalyear_last_day, FISCAL_YEAR_END[0])
    expect("fiscal year last month", company.fiscalyear_last_month, FISCAL_YEAR_END[1])
    expect("tax rounding", company.tax_calculation_rounding_method, "round_per_line")
    for label, tax, use in [("sale tax", company.account_sale_tax_id, "sale"),
                            ("purchase tax", company.account_purchase_tax_id, "purchase")]:
        expect(f"default {label} rate", (tax.amount, tax.amount_type), (VAT_RATE, "percent"))
        expect(f"default {label} use", tax.type_tax_use, use)
        expect(f"default {label} price include", tax.price_include, False)
    for code, account_type in ACCOUNT_TYPES.items():
        expect(f"account {code} type", _account(env, company, code).account_type, account_type)
    admin = env.ref("base.user_admin")
    expect("admin is Hotel Owner", admin.has_group("hotel_base.group_hotel_owner"), True)

    installed = set(env["ir.module.module"].search([("name", "in", MODULES), ("state", "=", "installed")]).mapped("name"))
    expect("modules not installed", sorted(set(MODULES) - installed), [])
    if "hotel_reservation" in installed:
        problems += _check_reservations(env)
    if "hotel_folio" in installed:
        problems += _check_folios(env, company)
    if "hotel_account_reports" in installed:
        problems += _check_access(env)
        problems += _check_reports(env, company)
    return problems


def _check_reservations(env):
    """The double-booking guarantee is in the database: btree_gist, the room exclusion constraint, and
    the jobs and sequence reservations rely on."""
    problems = []
    env.cr.execute("SELECT 1 FROM pg_extension WHERE extname = 'btree_gist'")
    if not env.cr.fetchone():
        problems.append("PostgreSQL extension btree_gist is missing")
    env.cr.execute("""
        SELECT pg_get_constraintdef(oid) FROM pg_constraint
         WHERE conrelid = 'hotel_room_occupancy'::regclass AND conname = 'hotel_room_occupancy_room_no_overlap'
    """)
    row = env.cr.fetchone()
    if not row or "EXCLUDE USING gist" not in row[0] or "holds_inventory" not in row[0]:
        problems.append(f"room exclusion constraint missing or wrong: {row and row[0]}")
    if not env["ir.sequence"].search_count([("code", "=", "hotel.reservation")]):
        problems.append("reservation number sequence (hotel.reservation) is missing")
    cron = env.ref("hotel_reservation.ir_cron_sync_out_of_order", raise_if_not_found=False)
    if not cron or not cron.active:
        problems.append("the hourly out-of-order refresh job is missing or inactive")
    return problems


def _check_folios(env, company):
    """Folio accounting: service charge 10% computed first and part of VAT's base, VAT-inclusive copies,
    the hotel accounts, one journal per payment method posting straight to its own account, the service
    products, and the tax maths of the confirmed example (1,000 + 100 + 165 = 1,265)."""
    problems = []

    def expect(label, actual, expected):
        if actual != expected:
            problems.append(f"{label}: expected {expected!r}, got {actual!r}")

    accounts = {}
    for code, account_type in [("110100", "income"), ("110200", "income"), ("110300", "income"),
                               ("305500", "liability_current"), ("221600", "asset_receivable")]:
        account = env["account.account"].search([("code", "=", code), ("company_ids", "in", company.id)], limit=1)
        accounts[code] = account
        expect(f"account {code} type", account.account_type, account_type)
    expect("city ledger account", company.hotel_city_ledger_account_id, accounts["221600"])
    expect("room revenue account", company.hotel_room_income_account_id, accounts["110100"])
    vat, vat_incl = company.account_sale_tax_id, company.hotel_vat_incl_tax_id
    expect("VAT (incl.)", (vat_incl.amount, vat_incl.price_include, vat_incl.tax_group_id),
           (vat.amount, True, vat.tax_group_id))
    for tax, included in ((company.hotel_service_charge_tax_id, False), (company.hotel_service_charge_incl_tax_id, True)):
        label = f"service charge tax {tax.name or '(missing)'}"
        expect(f"{label} rate", (tax.amount, tax.amount_type, tax.type_tax_use), (10.0, "percent", "sale"))
        expect(f"{label} included", tax.price_include, included)
        expect(f"{label} in VAT's base", tax.include_base_amount, True)
        expect(f"{label} before VAT", tax.sequence < vat.sequence, True)
        tax_accounts = tax.repartition_line_ids.filtered(lambda line: line.repartition_type == "tax").account_id
        expect(f"{label} account", tax_accounts, accounts["305500"])
    for taxes, price in [(company.hotel_service_charge_tax_id | vat, 1000.0),
                         (company.hotel_service_charge_incl_tax_id | vat_incl, 1265.0)]:
        result = taxes.compute_all(price, currency=company.currency_id, rounding_method="round_per_line")
        expect(f"taxes on {price}", (result["total_excluded"], result["total_included"]), (1000.0, 1265.0))

    journals = env["account.journal"].search([("company_id", "=", company.id), ("hotel_payment_method", "!=", False)])
    expect("payment journals", sorted(journals.mapped("hotel_payment_method")),
           sorted(["cash", "telebirr", "cbe_birr", "card", "bank_transfer"]))
    for journal in journals:
        lines = journal.inbound_payment_method_line_ids | journal.outbound_payment_method_line_ids
        if not lines or any(line.payment_account_id != journal.default_account_id for line in lines):
            problems.append(f"journal {journal.name}: payments must post to its own account")
    products = env["product.product"].search([("company_id", "=", company.id), ("hotel_service_type", "!=", False)])
    expect("service products", sorted(products.mapped("hotel_service_type")), ["laundry", "minibar", "restaurant"])
    expect("service charge on laundry",
           products.filtered(lambda p: p.hotel_service_type == "laundry").hotel_service_charge, False)
    if not env["ir.sequence"].search_count([("code", "=", "hotel.folio")]):
        problems.append("folio number sequence (hotel.folio) is missing")
    cron = env.ref("hotel_folio.ir_cron_post_room_nights", raise_if_not_found=False)
    if not cron or not cron.active:
        problems.append("the room-night posting job is missing or inactive")
    return problems


def _check_access(env):
    """Who sees the accounting reports: Owner read-only, the admin (accountant) in full, staff not at all."""
    problems = []
    admin = env.ref("base.user_admin")
    owner = env.ref("hotel_base.group_hotel_owner")
    readonly = env.ref("account.group_account_readonly")
    if readonly not in owner.all_implied_ids:
        problems.append("Hotel Owner does not imply account.group_account_readonly")
    for group in ("account.group_account_user", "account.group_account_readonly"):
        if not admin.has_group(group):
            problems.append(f"admin lacks {group}")
    for xmlid in ("hotel_base.group_hotel_front_desk", "hotel_base.group_hotel_housekeeping"):
        if readonly in env.ref(xmlid).all_implied_ids:
            problems.append(f"{xmlid} implies account.group_account_readonly (staff must not see accounting)")
    # The menus accountants and owners need are visible to the admin.
    visible = env["ir.ui.menu"].with_user(admin)._visible_menu_ids()
    for menu in ("mis_builder.mis_report_finance_menu", "account_financial_report.menu_oca_reports",
                 "account_financial_report.menu_general_ledger_wizard", "account_financial_report.menu_trial_balance_wizard"):
        if env.ref(menu).id not in visible:
            problems.append(f"menu {menu} is not visible to the admin")
    return problems


def _check_reports(env, company):
    problems = []
    pl = env.ref("hotel_account_reports.mis_report_pl")
    bs = env.ref("hotel_account_reports.mis_report_bs")
    for report, expected in ((pl, PL_KPIS), (bs, BS_KPIS)):
        names = set(report.kpi_ids.mapped("name"))
        if names != expected:
            problems.append(f"MIS report {report.name}: missing {sorted(expected - names)}, unexpected {sorted(names - expected)}")

    today = fields.Date.context_today(env.user)
    fy = env["date.range"].search([
        ("type_id", "=", env.ref("hotel_account_reports.date_range_type_fiscal_year").id),
        ("date_start", "<=", today), ("date_end", ">=", today),
    ])
    cron = env.ref("hotel_account_reports.ir_cron_create_next_fiscal_year", raise_if_not_found=False)
    if not cron or not cron.active:
        problems.append("the yearly job that adds next fiscal year's date range is missing or inactive")
    if len(fy) != 1:
        problems.append(f"expected one fiscal-year date range covering {today}, found {len(fy)}")
    else:
        # The OCA General Ledger / Trial Balance open on that fiscal year (hotel_account_reports).
        for model in ("general.ledger.report.wizard", "trial.balance.report.wizard"):
            values = env[model].default_get(["date_range_id", "date_from", "date_to", "company_id"])
            got = (values.get("date_range_id"), values.get("date_from"), values.get("date_to"))
            if got != (fy.id, fy.date_start, fy.date_end):
                problems.append(f"{model} opens on {got}, expected {fy.name} ({fy.date_start} - {fy.date_end})")

    # Both ready-made reports compute, with all their columns valid.
    for xmlid in ("hotel_account_reports.mis_instance_pl", "hotel_account_reports.mis_instance_bs"):
        instance = env.ref(xmlid)
        if instance.company_id != company:
            problems.append(f"{xmlid}: company is {instance.company_id.name}, expected {company.name}")
        invalid = instance.period_ids.filtered(lambda p: not p.valid).mapped("name")
        if invalid:
            problems.append(f"{xmlid}: columns without valid dates: {invalid}")
        try:
            instance.compute()
        except Exception as error:  # noqa: BLE001 - reported as a build problem
            problems.append(f"{xmlid}: compute failed: {error}")

    if fy:
        values = bs.evaluate(bs._prepare_aep(company), fy.date_start, today)
        if float(values["check"] or 0.0):
            problems.append(f"balance sheet check line is {values['check']}, expected 0")

    # Every expense account lands in exactly one P&L line: at most one code-range line,
    # otherwise "other_exp". A code-range line must only hold expense accounts.
    aep = pl._prepare_aep(company)
    kpis = {kpi.name: kpi for kpi in pl.kpi_ids}
    line_ids = {name: aep.get_account_ids_for_expr(kpis[name].expression) for name in PL_EXPENSE_LINES}
    expense_ids = set(env["account.account"].search(
        [("account_type", "in", EXPENSE_TYPES), ("company_ids", "in", company.id)]).ids)
    for account_id in expense_ids:
        lines = [name for name, ids in line_ids.items() if account_id in ids]
        if len(lines) > 1:
            problems.append(f"expense account {env['account.account'].browse(account_id).code} is in several P&L lines: {lines}")
    for name, ids in line_ids.items():
        if ids - expense_ids:
            problems.append(f"P&L line {name} selects non-expense accounts {sorted(ids - expense_ids)}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["prepare", "finalize"])
    parser.add_argument("database")
    parser.add_argument("--config", default="/etc/odoo/odoo.conf")
    args = parser.parse_args()

    config.parse_config(["-c", args.config], setup_logging=True)
    with Registry(args.database).cursor() as cr:
        env = api.Environment(cr, api.SUPERUSER_ID, {})
        if args.step == "prepare":
            prepare(env)
        else:
            finalize(env)


if __name__ == "__main__":
    main()
