from odoo import fields, models

SERVICE_TYPES = [
    ("room", "Room night"),
    ("restaurant", "Restaurant"),
    ("minibar", "Minibar"),
    ("laundry", "Laundry"),
    ("other", "Other service"),
]


class ProductTemplate(models.Model):
    _inherit = "product.template"

    hotel_service_type = fields.Selection(
        SERVICE_TYPES, string="Hotel Service",
        help="Products with a hotel service type can be charged to folios.",
    )
    hotel_service_charge = fields.Boolean(
        string="Service Charge 10%",
        help="Folio charges of this product get the 10% service charge (VAT is then charged on top of it).",
    )
    hotel_price_included = fields.Boolean(
        string="Prices Include Service Charge and VAT",
        help="Amounts entered for this service already include the service charge (if any) and VAT. "
             "Room nights follow their rate plan instead.",
    )
