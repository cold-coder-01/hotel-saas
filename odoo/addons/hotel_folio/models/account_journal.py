from odoo import fields, models

PAYMENT_METHODS = [
    ("cash", "Cash"),
    ("telebirr", "Telebirr"),
    ("cbe_birr", "CBE Birr"),
    ("card", "Card"),
    ("bank_transfer", "Bank transfer"),
]


class AccountJournal(models.Model):
    _inherit = "account.journal"

    hotel_payment_method = fields.Selection(
        PAYMENT_METHODS, string="Hotel Payment Method", copy=False,
        help="Folio payments taken with this method are recorded in this journal (one journal per method).",
    )

    _hotel_payment_method_uniq = models.Constraint(
        "UNIQUE(company_id, hotel_payment_method)",
        "Each hotel payment method has one journal per company.",
    )
