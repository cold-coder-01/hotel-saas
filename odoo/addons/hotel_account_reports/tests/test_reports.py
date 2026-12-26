from datetime import date

from odoo import fields
from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import Form, TransactionCase, freeze_time, new_test_user, tagged

REPORT_MENUS = (
    "mis_builder.mis_report_finance_menu",
    "account_financial_report.menu_oca_reports",
    "account_financial_report.menu_general_ledger_wizard",
    "account_financial_report.menu_trial_balance_wizard",
)
# The menus that gate access. Leaf menus (e.g. General Ledger) carry no groups of their own, so
# _visible_menu_ids() lists them for anyone; they are only reachable through these parents.
GATING_MENUS = (
    "account.menu_finance",  # the Invoicing/Accounting app itself
    "mis_builder.mis_report_finance_menu",
    "account_financial_report.menu_oca_reports",
)
# wizard model, HTML report (what the browser shows), XLSX report
OCA_WIZARDS = {
    "general_ledger": ("general.ledger.report.wizard", "account_financial_report.general_ledger",
                       "a_f_r.report_general_ledger_xlsx"),
    "trial_balance": ("trial.balance.report.wizard", "account_financial_report.trial_balance",
                      "a_f_r.report_trial_balance_xlsx"),
}


@tagged("post_install", "-at_install")
class TestHotelAccountReports(TransactionCase):
    """Runs on a database built like the template: main company on the Ethiopian chart (l10n_et),
    with the account types corrected by scripts/configure_template.py finalize."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.pl = cls.env.ref("hotel_account_reports.mis_report_pl")
        cls.bs = cls.env.ref("hotel_account_reports.mis_report_bs")
        cls.today = fields.Date.context_today(cls.env.user)
        cls.journal = cls.env["account.journal"].search(
            [("company_id", "=", cls.company.id), ("type", "=", "general")], limit=1,
        )
        # A room sale with 15% VAT, then costs: cost of sales, staff, utilities, interest.
        cls._post([("2211", 1150), ("1100", -1000), ("3007", -150)])
        cls._post([("5111", 200), ("6111", 300), ("6257", 100), ("6434", 50), ("3002", -650)])
        cls.users = {
            role: new_test_user(cls.env, login=f"rep_{role}", groups=f"hotel_base.group_hotel_{role}",
                                company_id=cls.company.id, company_ids=[(6, 0, cls.company.ids)])
            for role in ("owner", "front_desk", "housekeeping")
        }

    @classmethod
    def _account(cls, code):
        """Account from l10n_et template code (the chart pads it to 6 digits: 2211 -> 221100),
        or an account created by the test (`code` is then its full code)."""
        account = cls.env.ref(f"account.{cls.company.id}_l10n_et{code}", raise_if_not_found=False)
        if not account:
            account = cls.env["account.account"].with_company(cls.company).search(
                [("code", "=", code), ("company_ids", "in", cls.company.id)], limit=1,
            )
        assert account, f"account {code} not found"
        return account

    @classmethod
    def _post(cls, lines):
        move = cls.env["account.move"].create({
            "move_type": "entry",
            "journal_id": cls.journal.id,
            "date": cls.today,
            "line_ids": [
                Command.create({
                    "account_id": cls._account(code).id,
                    "debit": max(amount, 0),
                    "credit": max(-amount, 0),
                })
                for code, amount in lines
            ],
        })
        move.action_post()
        return move

    def _fiscal_year(self):
        return self.env["date.range"].search([
            ("type_id", "=", self.env.ref("hotel_account_reports.date_range_type_fiscal_year").id),
            ("date_start", "<=", self.today), ("date_end", ">=", self.today),
        ])

    def _run_oca_report(self, user, name):
        """Run an OCA wizard as `user` and render it as HTML (as the browser does) and XLSX."""
        model, html_report, xlsx_report = OCA_WIZARDS[name]
        wizard = self.env[model].with_user(user).create({
            "date_from": self._fiscal_year().date_start, "date_to": self.today, "company_id": self.company.id,
        })
        data = wizard._prepare_report_data()
        reports = self.env["ir.actions.report"].with_user(user)
        html, _ = reports._render_qweb_html(html_report, wizard.ids, data=data)
        xlsx, _ = reports._render_xlsx(xlsx_report, wizard.ids, data)
        return html.decode() if isinstance(html, bytes) else str(html), xlsx

    def _evaluate(self, report):
        fy = self._fiscal_year()
        aep = report._prepare_aep(self.company)
        values = report.evaluate(aep, fy.date_start, fy.date_end)
        # AccountingNone (no entries) counts as 0.
        return {kpi.name: float(values[kpi.name] or 0.0) for kpi in report.kpi_ids}

    def test_profit_and_loss(self):
        v = self._evaluate(self.pl)
        self.assertEqual(
            {k: v[k] for k in ("rev", "cos", "gross", "other_inc", "staff", "opex", "dep", "fin", "other_exp", "exp_total", "net")},
            {"rev": 1000, "cos": 200, "gross": 800, "other_inc": 0, "staff": 300, "opex": 100, "dep": 0,
             "fin": 50, "other_exp": 0, "exp_total": 450, "net": 350},
        )

    def test_other_expenses_catch_accounts_outside_the_code_ranges(self):
        account = self.env["account.account"].create({
            "code": "700100", "name": "Hotel test expense", "account_type": "expense",
            "company_ids": [Command.set(self.company.ids)],
        })
        self._post([(account.code, 25), ("3002", -25)])
        v = self._evaluate(self.pl)
        self.assertEqual((v["other_exp"], v["exp_total"], v["net"]), (25, 475, 325))

    def test_balance_sheet_balances(self):
        v = self._evaluate(self.bs)
        self.assertEqual(
            {k: v[k] for k in ("ca", "nca", "assets", "cl", "ncl", "liabilities", "capital", "earnings", "equity", "liab_equity", "check")},
            {"ca": 1150, "nca": 0, "assets": 1150, "cl": 800, "ncl": 0, "liabilities": 800,
             "capital": 0, "earnings": 350, "equity": 350, "liab_equity": 1150, "check": 0},
        )

    def test_vat_and_withholding_accounts_retyped(self):
        # configure_template.py finalize corrects these l10n_et types; VAT payable (3007) is in "cl" above.
        for code in ("2212", "2213", "2214"):
            self.assertEqual(self._account(code).account_type, "asset_current", code)
        for code in ("3006", "3007", "3008"):
            self.assertEqual(self._account(code).account_type, "liability_current", code)

    def test_instances_compute(self):
        for xmlid in ("hotel_account_reports.mis_instance_pl", "hotel_account_reports.mis_instance_bs"):
            instance = self.env.ref(xmlid)
            self.assertEqual(instance.company_id, self.company)
            self.assertTrue(all(period.valid for period in instance.period_ids), xmlid)
            self.assertTrue(instance.compute()["body"], xmlid)

    # --- who sees the reports ------------------------------------------------------

    def test_owner_reads_reports_read_only(self):
        owner = self.users["owner"]
        self.assertTrue(owner.has_group("account.group_account_readonly"))
        self.assertFalse(owner.has_group("account.group_account_user"))
        visible = self.env["ir.ui.menu"].with_user(owner)._visible_menu_ids()
        for menu in REPORT_MENUS + GATING_MENUS:
            self.assertIn(self.env.ref(menu).id, visible, menu)
        for xmlid in ("hotel_account_reports.mis_instance_pl", "hotel_account_reports.mis_instance_bs"):
            self.assertTrue(self.env.ref(xmlid).with_user(owner).compute()["body"], xmlid)
        html, xlsx = self._run_oca_report(owner, "general_ledger")
        self.assertIn("110000", html)  # the revenue account posted in setUpClass
        self.assertTrue(xlsx)
        html, xlsx = self._run_oca_report(owner, "trial_balance")
        self.assertIn("221100", html)  # trade debtors
        self.assertTrue(xlsx)
        # Read-only: an Owner can't post entries.
        with self.assertRaises(AccessError):
            self.env["account.move"].with_user(owner).create({"move_type": "entry", "journal_id": self.journal.id})

    def test_staff_cannot_read_reports(self):
        for role in ("front_desk", "housekeeping"):
            user = self.users[role]
            with self.subTest(role=role):
                self.assertFalse(user.has_group("account.group_account_readonly"))
                visible = self.env["ir.ui.menu"].with_user(user)._visible_menu_ids()
                for menu in GATING_MENUS:
                    self.assertNotIn(self.env.ref(menu).id, visible, menu)
                with self.assertRaises(AccessError):
                    self.env.ref("hotel_account_reports.mis_instance_pl").with_user(user).compute()
                for name in OCA_WIZARDS:
                    with self.assertRaises(AccessError):
                        self._run_oca_report(user, name)

    # --- wizard defaults -----------------------------------------------------------

    def test_wizards_open_on_the_current_fiscal_year(self):
        owner = self.users["owner"]
        fy = self._fiscal_year()
        for name in OCA_WIZARDS:
            model = OCA_WIZARDS[name][0]
            with self.subTest(wizard=name):
                # As the back office opens it: defaults, then onchanges (incl. the company one).
                form = Form(self.env[model].with_user(owner))
                self.assertEqual(form.date_range_id, fy)
                self.assertEqual((form.date_from, form.date_to), (fy.date_start, fy.date_end))
                wizard = form.save()
                html, _ = self.env["ir.actions.report"].with_user(owner)._render_qweb_html(
                    OCA_WIZARDS[name][1], wizard.ids, data=wizard._prepare_report_data())
                self.assertIn("110000", html.decode() if isinstance(html, bytes) else str(html))

    def test_wizard_default_follows_the_date(self):
        # 8 July - 31 December is where OCA's own General Ledger default leaves the start date empty.
        fy_2026 = ("FY 2026/27 (2019 EFY)", date(2026, 7, 8), date(2027, 7, 7))
        cases = {
            "2026-07-07": ("FY 2025/26 (2018 EFY)", date(2025, 7, 8), date(2026, 7, 7)),
            "2026-07-08": fy_2026,
            "2026-12-25": fy_2026,
            "2027-01-01": fy_2026,
            "2027-07-07": fy_2026,
        }
        for day, (name, start, end) in cases.items():
            for model, _html, _xlsx in OCA_WIZARDS.values():
                with self.subTest(day=day, wizard=model), freeze_time(day):
                    values = self.env[model].default_get(["date_range_id", "date_from", "date_to", "company_id"])
                    fy = self.env["date.range"].browse(values["date_range_id"])
                    self.assertEqual((fy.name, values["date_from"], values["date_to"]), (name, start, end))

    def test_wizard_default_keeps_context_dates(self):
        # A caller that asks for a period (context defaults) gets that period, not the fiscal year.
        for model, _html, _xlsx in OCA_WIZARDS.values():
            with self.subTest(wizard=model):
                values = self.env[model].with_context(
                    default_date_from="2026-12-01", default_date_to="2026-12-31",
                ).default_get(["date_range_id", "date_from", "date_to"])
                self.assertFalse(values.get("date_range_id"))
                self.assertEqual((str(values["date_from"]), str(values["date_to"])), ("2026-12-01", "2026-12-31"))

    def test_wizard_default_without_a_fiscal_year_range(self):
        # Past the last range (FY 2030/31) the OCA defaults stay; nothing breaks.
        with freeze_time("2032-01-15"):
            values = self.env["trial.balance.report.wizard"].default_get(["date_range_id", "date_from", "date_to"])
        self.assertFalse(values.get("date_range_id"))

    def test_open_items_and_aged_balance_keep_all_open_entries(self):
        # Their start date drops older entries, so it stays empty: last year's unpaid invoices
        # must still show. "As of" stays today.
        for model in ("open.items.report.wizard", "aged.partner.balance.report.wizard"):
            with self.subTest(wizard=model):
                values = self.env[model].default_get(["date_at", "date_from"])
                self.assertEqual(values["date_at"], self.today)
                self.assertFalse(values.get("date_from"))

    # --- yearly job: next fiscal year's range ----------------------------------------

    def _fy_ranges(self):
        return self.env["date.range"].search(
            [("type_id", "=", self.env.ref("hotel_account_reports.date_range_type_fiscal_year").id)],
            order="date_start",
        )

    def test_cron_is_scheduled_yearly(self):
        cron = self.env.ref("hotel_account_reports.ir_cron_create_next_fiscal_year")
        self.assertTrue(cron.active)
        self.assertEqual((cron.interval_number, cron.interval_type), (12, "months"))
        self.assertEqual(cron.code.strip(), "model._cron_create_next_fiscal_year()")
        self.assertEqual(cron.model_id.model, "date.range")

    def test_cron_creates_next_fiscal_year_when_missing(self):
        # Past the template's last range (FY 2030/31): during FY 2030/31 the next one is missing.
        cases = {
            "2030-07-08": ["FY 2031/32 (2024 EFY)"],                            # first day of FY 2030/31
            "2031-07-07": ["FY 2031/32 (2024 EFY)"],                            # last day of FY 2030/31
            "2031-07-08": ["FY 2031/32 (2024 EFY)", "FY 2032/33 (2025 EFY)"],  # current one missing too
        }
        for day, names in cases.items():
            with self.subTest(day=day):
                with freeze_time(day):
                    created = self.env["date.range"]._cron_create_next_fiscal_year()
                self.assertEqual(created.sorted("date_start").mapped("name"), names)
                for fy in created:
                    self.assertEqual((fy.date_start.month, fy.date_start.day), (7, 8))
                    self.assertEqual(fy.date_end, date(fy.date_start.year + 1, 7, 7))
                    self.assertFalse(fy.company_id)
                created.unlink()

    def test_cron_is_idempotent_and_keeps_existing_ranges(self):
        before = self._fy_ranges()
        with freeze_time("2026-12-25"):  # FY 2026/27 and 2027/28 exist in the template
            self.assertFalse(self.env["date.range"]._cron_create_next_fiscal_year())
        with freeze_time("2030-12-25"):
            first = self.env["date.range"]._cron_create_next_fiscal_year()
            second = self.env["date.range"]._cron_create_next_fiscal_year()
        self.assertEqual(first.mapped("name"), ["FY 2031/32 (2024 EFY)"])
        self.assertFalse(second)
        self.assertEqual(self._fy_ranges(), before | first)
        # The chain stays gap-free and without overlaps.
        ranges = self._fy_ranges()
        for previous, current in zip(ranges, ranges[1:]):
            self.assertEqual((current.date_start - previous.date_end).days, 1)

    def test_cron_respects_a_hand_made_range(self):
        # An accountant created next year's range by hand (other name, shifted dates): leave it.
        fy_type = self.env.ref("hotel_account_reports.date_range_type_fiscal_year")
        manual = self.env["date.range"].create({
            "name": "Next year (manual)", "type_id": fy_type.id, "company_id": False,
            "date_start": date(2031, 7, 1), "date_end": date(2032, 6, 30),
        })
        with freeze_time("2030-12-25"):
            self.assertFalse(self.env["date.range"]._cron_create_next_fiscal_year())
        self.assertTrue(manual.exists())

    def test_cron_runs_as_scheduled(self):
        # Through the scheduled action's own server action (the code the scheduler runs), as its
        # user; method_direct_trigger would run it on the cron cursor, outside the test transaction.
        cron = self.env.ref("hotel_account_reports.ir_cron_create_next_fiscal_year")
        with freeze_time("2030-12-25"):
            cron.ir_actions_server_id.with_user(cron.user_id).run()
        self.assertIn("FY 2031/32 (2024 EFY)", self._fy_ranges().mapped("name"))

    def test_fiscal_years_run_8_july_to_7_july(self):
        ranges = self.env["date.range"].search(
            [("type_id", "=", self.env.ref("hotel_account_reports.date_range_type_fiscal_year").id)],
            order="date_start",
        )
        # The template ships FY 2024/25 - FY 2030/31; the yearly job adds later ones.
        self.assertGreaterEqual(len(ranges), 7)
        self.assertEqual(ranges[0].name, "FY 2024/25 (2017 EFY)")
        for previous, current in zip(ranges, ranges[1:]):
            self.assertEqual((current.date_start - previous.date_end).days, 1)
        for fy in ranges:
            self.assertEqual((fy.date_start.month, fy.date_start.day), (7, 8))
            self.assertEqual(fy.date_end, date(fy.date_start.year + 1, 7, 7))
            self.assertEqual(fy.name, f"FY {fy.date_start.year}/{str(fy.date_end.year)[2:]} ({fy.date_end.year - 8} EFY)")
