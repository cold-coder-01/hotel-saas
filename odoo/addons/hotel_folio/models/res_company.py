from odoo import fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .account_journal import PAYMENT_METHODS

SERVICE_CHARGE_RATE = 10.0
# code, name, type, reconcile. The accountant may rename or renumber them; the company fields keep track.
ACCOUNTS = {
    "room_income": ("110100", "Room revenue", "income", False),
    "fnb_income": ("110200", "Food and beverage revenue", "income", False),
    "other_income": ("110300", "Laundry and other services revenue", "income", False),
    # Paid out to staff: a liability, not revenue (to be confirmed by the hotel's accountant).
    "service_charge": ("305500", "Service charge payable", "liability_current", False),
    # Company accounts billed at check-out (city ledger), kept apart from walk-in guests' receivables.
    "city_ledger": ("221600", "City ledger", "asset_receivable", True),
}
JOURNALS = {  # payment method: (code, type)
    "cash": ("CSH", "cash"),
    "telebirr": ("TLB", "bank"),
    "cbe_birr": ("CBEB", "bank"),
    "card": ("CARD", "bank"),
    "bank_transfer": ("BTR", "bank"),
}
SERVICES = [  # service type, name, code, income account key, service charge
    ("restaurant", "Restaurant", "SVC-RES", "fnb_income", True),
    ("minibar", "Minibar", "SVC-MIN", "fnb_income", True),
    ("laundry", "Laundry", "SVC-LAU", "other_income", False),
]


class ResCompany(models.Model):
    _inherit = "res.company"

    hotel_service_charge_tax_id = fields.Many2one("account.tax", string="Service Charge Tax", check_company=True)
    hotel_service_charge_incl_tax_id = fields.Many2one(
        "account.tax", string="Service Charge Tax (Included)", check_company=True,
    )
    hotel_vat_incl_tax_id = fields.Many2one("account.tax", string="VAT (Included)", check_company=True)
    hotel_room_income_account_id = fields.Many2one("account.account", string="Room Revenue Account")
    hotel_city_ledger_account_id = fields.Many2one("account.account", string="City Ledger Account")

    # --- taxes of a folio line ---------------------------------------------------------------------

    def _hotel_folio_taxes(self, service_charge, included):
        """Taxes of a folio charge, service charge first (it is part of VAT's base).
        `included`: the amount already contains them (VAT-inclusive rate plans such as BAR)."""
        self.ensure_one()
        company = self.sudo()
        vat = company.hotel_vat_incl_tax_id if included else company.account_sale_tax_id
        charge = company.hotel_service_charge_incl_tax_id if included else company.hotel_service_charge_tax_id
        if not vat or (service_charge and not charge):
            raise UserError(self.env._(
                "Folio taxes are not set up for %(company)s. Ask the administrator to run the hotel accounting setup.",
                company=self.name,
            ))
        return (charge if service_charge else self.env["account.tax"]) | vat

    def _hotel_service_charge_taxes(self):
        return self.sudo().hotel_service_charge_tax_id | self.sudo().hotel_service_charge_incl_tax_id

    # --- setup (idempotent) ------------------------------------------------------------------------

    def _hotel_folio_setup(self):
        """Accounts, service charge and VAT-inclusive taxes, one journal per payment method and the
        service products folios charge. Safe to run again: existing records are reused."""
        for company in self.sudo():
            if not company.chart_template or not company.account_sale_tax_id:
                continue
            accounts = {key: company._hotel_account(*spec) for key, spec in ACCOUNTS.items()}
            group = company._hotel_service_charge_group()
            vals = {
                "hotel_room_income_account_id": accounts["room_income"].id,
                "hotel_city_ledger_account_id": accounts["city_ledger"].id,
            }
            if not company.hotel_service_charge_tax_id:
                vals["hotel_service_charge_tax_id"] = company._hotel_service_charge_tax(
                    accounts["service_charge"], group, included=False).id
            if not company.hotel_service_charge_incl_tax_id:
                vals["hotel_service_charge_incl_tax_id"] = company._hotel_service_charge_tax(
                    accounts["service_charge"], group, included=True).id
            if not company.hotel_vat_incl_tax_id:
                vals["hotel_vat_incl_tax_id"] = company._hotel_vat_included_tax().id
            company.write(vals)
            company._hotel_payment_journals()
            company._hotel_service_products(accounts)
            # Room-night products created before the setup (hotel_base) get the room revenue account.
            room_types = self.env["hotel.room.type"].sudo().with_context(active_test=False).search([
                ("company_id", "=", company.id), ("product_id", "!=", False),
            ])
            for product in room_types.product_id:
                product.with_company(company).write({
                    "property_account_income_id": accounts["room_income"].id,
                    "hotel_service_type": "room",
                    "hotel_service_charge": True,
                })

    def _hotel_account(self, code, name, account_type, reconcile):
        Account = self.env["account.account"].with_company(self)
        account = Account.search([*Account._check_company_domain(self), ("code", "=", code)], limit=1)
        return account or Account.create({
            "code": code, "name": name, "account_type": account_type, "reconcile": reconcile,
            "company_ids": [Command.link(self.id)],
        })

    def _hotel_service_charge_group(self):
        Group = self.env["account.tax.group"]
        group = Group.search([("company_id", "=", self.id), ("name", "=", "Service charge 10%")], limit=1)
        return group or Group.create({
            "name": "Service charge 10%", "company_id": self.id, "country_id": self.account_fiscal_country_id.id,
            "sequence": 0,
        })

    def _hotel_service_charge_tax(self, account, group, included):
        """10% on the price; part of the base of the taxes after it (VAT is charged on price + service charge)."""
        name = "Service charge 10% (incl.)" if included else "Service charge 10%"
        Tax = self.env["account.tax"]
        tax = Tax.with_context(active_test=False).search([
            ("company_id", "=", self.id), ("name", "=", name), ("type_tax_use", "=", "sale"),
        ], limit=1)
        if tax:
            return tax
        repartition = [
            Command.create({"document_type": document, "repartition_type": "base"})
            for document in ("invoice", "refund")
        ] + [
            Command.create({"document_type": document, "repartition_type": "tax", "account_id": account.id})
            for document in ("invoice", "refund")
        ]
        return Tax.create({
            "name": name, "description": "SC 10%", "invoice_label": "Service charge 10%",
            "amount_type": "percent", "amount": SERVICE_CHARGE_RATE, "type_tax_use": "sale",
            "company_id": self.id, "country_id": self.account_fiscal_country_id.id, "tax_group_id": group.id,
            "sequence": 0, "include_base_amount": True,
            "price_include_override": "tax_included" if included else "tax_excluded",
            "repartition_line_ids": repartition,
        })

    def _hotel_vat_included_tax(self):
        """A price-included copy of the company's VAT (decision 21): same rate, group and accounts."""
        vat = self.account_sale_tax_id
        name = f"{vat.name} (incl.)"
        existing = self.env["account.tax"].with_context(active_test=False).search([
            ("company_id", "=", self.id), ("name", "=", name), ("type_tax_use", "=", "sale"),
        ], limit=1)
        return existing or vat.copy({
            "name": name, "price_include_override": "tax_included", "is_base_affected": True,
            "invoice_label": f"{vat.invoice_label or vat.name} (incl.)",
        })

    def _hotel_payment_journals(self):
        Journal = self.env["account.journal"].with_company(self)
        for method, label in PAYMENT_METHODS:
            journal = Journal.search([("company_id", "=", self.id), ("hotel_payment_method", "=", method)], limit=1)
            if not journal:
                code, journal_type = JOURNALS[method]
                journal = Journal.create({
                    "name": label, "code": code, "type": journal_type, "company_id": self.id,
                    "hotel_payment_method": method,
                })
            # Payments only get a journal entry when their method line has an outstanding account:
            # post them straight to the journal's own account (cash box, wallet, card or bank clearing).
            for line in journal.inbound_payment_method_line_ids | journal.outbound_payment_method_line_ids:
                if not line.payment_account_id:
                    line.payment_account_id = journal.default_account_id

    def _hotel_service_products(self, accounts):
        category = self.env["product.category"].search([("name", "=", "Hotel services")], limit=1) or \
            self.env["product.category"].create({"name": "Hotel services"})
        Template = self.env["product.template"].with_company(self)
        for service_type, name, code, account_key, service_charge in SERVICES:
            template = Template.with_context(active_test=False).search([
                ("company_id", "=", self.id), ("hotel_service_type", "=", service_type),
            ], limit=1)
            if template:
                continue
            Template.with_context(allowed_company_ids=self.ids).create({
                "name": name, "default_code": code, "type": "service", "sale_ok": True, "purchase_ok": False,
                "list_price": 0.0, "company_id": self.id, "categ_id": category.id,
                "taxes_id": [Command.set(self.account_sale_tax_id.ids)],
                "property_account_income_id": accounts[account_key].id,
                "hotel_service_type": service_type, "hotel_service_charge": service_charge,
            })
