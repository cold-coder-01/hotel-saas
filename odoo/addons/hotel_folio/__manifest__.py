{
    "name": "Hotel SaaS - Folios",
    "summary": "Guest and master folios: room nights, extras, service charge and VAT, payments, invoices",
    "version": "19.0.0.1.0",
    "category": "Services/Hotel",
    "license": "LGPL-3",
    "author": "Synergy Tech Solution",
    # Never depend on hotel_account_reports or another AGPL module (decision 25).
    "depends": ["hotel_reservation", "account"],
    "data": [
        "security/hotel_folio_security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "data/ir_cron_data.xml",
        "views/hotel_folio_views.xml",
        "views/res_partner_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
}
