{
    "name": "Hotel SaaS - Base",
    "summary": "Properties, floors, room types, rooms, amenities and rate plans",
    "version": "19.0.0.1.3",
    "category": "Services/Hotel",
    "license": "LGPL-3",
    "author": "Synergy Tech Solution",
    # product: room-night products the folio will invoice; mail: chatter and tracking.
    # account is deliberately not a dependency: taxes and invoicing live in hotel_folio.
    "depends": ["product", "mail"],
    "data": [
        "security/hotel_security.xml",
        "security/ir.model.access.csv",
        "data/hotel_amenity_data.xml",
        "views/hotel_property_views.xml",
        "views/hotel_floor_views.xml",
        "views/hotel_amenity_views.xml",
        "views/hotel_room_type_views.xml",
        "views/hotel_room_views.xml",
        "views/hotel_rate_plan_views.xml",
        "views/hotel_menus.xml",
    ],
    "installable": True,
    "application": True,
}
