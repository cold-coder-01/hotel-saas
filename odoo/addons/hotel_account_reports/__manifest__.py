{
    "name": "Hotel SaaS - Accounting Reports",
    "summary": "P&L and balance sheet (MIS Builder) for the Ethiopian chart, Ethiopian fiscal years",
    "version": "19.0.0.2.0",
    "category": "Accounting/Accounting",
    # AGPL-3, unlike the other hotel_* modules (LGPL-3): it depends on AGPL-3 OCA modules.
    # See docs/decisions.md. It holds report data, no business logic, plus one access rule
    # (Hotel Owner implies account.group_account_readonly: reports and journal entries, read-only),
    # the fiscal-year defaults of the OCA General Ledger / Trial Balance wizards and a yearly job
    # that adds next fiscal year's date range (models/).
    "license": "AGPL-3",
    "author": "Synergy Tech Solution",
    # account_financial_report and account_tax_balance are not used by the data here; they are
    # listed so that every tenant gets the OCA ledgers, trial balance and tax balance with them.
    "depends": ["l10n_et", "mis_builder", "account_financial_report", "account_tax_balance"],
    "data": [
        "security/hotel_account_security.xml",
        "data/date_range_data.xml",
        "data/ir_cron_data.xml",
        "data/mis_report_style_data.xml",
        "data/mis_report_pl_data.xml",
        "data/mis_report_bs_data.xml",
        "data/mis_report_instance_data.xml",
    ],
    "installable": True,
}
