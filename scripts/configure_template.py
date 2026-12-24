#!/usr/bin/env python3
"""Ethiopian company setup for the hotel template, run by create_template.sh in two passes.

    prepare <db>   before account is installed: country Ethiopia, currency ETB
                   (the chart of accounts is chosen from the country, and the currency
                   is hard to change once accounting exists)
    finalize <db>  after account + l10n_et: make sure the Ethiopian chart is loaded, set the
                   fiscal year end (Sene 30 = 7 July), then check everything; exit 1 on any problem
"""

import argparse
import sys

from odoo import api
from odoo.modules.registry import Registry
from odoo.tools import config

CHART = "et"
FISCAL_YEAR_END = (7, "7")  # day, month: Sene 30 = 7 July
VAT_RATE = 15.0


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
    day, month = FISCAL_YEAR_END
    company.write({"fiscalyear_last_day": day, "fiscalyear_last_month": month})
    problems = check(env, company)
    for problem in problems:
        print(f"CHECK FAILED: {problem}", file=sys.stderr)
    if problems:
        sys.exit(1)
    print(
        f"Template OK: chart {company.chart_template}, {company.currency_id.name}, "
        f"fiscal year ends {company.fiscalyear_last_day}/{company.fiscalyear_last_month}, "
        f"sale tax {company.account_sale_tax_id.name}, purchase tax {company.account_purchase_tax_id.name}"
    )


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
    for label, tax, use in [("sale tax", company.account_sale_tax_id, "sale"),
                            ("purchase tax", company.account_purchase_tax_id, "purchase")]:
        expect(f"default {label} rate", (tax.amount, tax.amount_type), (VAT_RATE, "percent"))
        expect(f"default {label} use", tax.type_tax_use, use)
        expect(f"default {label} price include", tax.price_include, False)
    admin = env.ref("base.user_admin")
    expect("admin is Hotel Owner", admin.has_group("hotel_base.group_hotel_owner"), True)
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
