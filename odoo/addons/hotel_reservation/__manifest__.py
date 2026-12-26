{
    "name": "Hotel SaaS - Reservations",
    "summary": "Reservations, room assignment, out-of-order blocks, availability, check-in and check-out",
    "version": "19.0.0.1.0",
    "category": "Services/Hotel",
    "license": "LGPL-3",
    "author": "Synergy Tech Solution",
    # account is deliberately not a dependency: folios, payments and invoices live in hotel_folio.
    "depends": ["hotel_base", "mail"],
    "data": [
        "security/hotel_reservation_security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "data/ir_cron_data.xml",
        "views/hotel_reservation_views.xml",
        "views/hotel_room_block_views.xml",
        "views/res_partner_views.xml",
        "views/hotel_reservation_menus.xml",
    ],
    "pre_init_hook": "pre_init_hook",
    "installable": True,
    "application": False,
}
