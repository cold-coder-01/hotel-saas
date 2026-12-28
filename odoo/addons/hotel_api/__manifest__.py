{
    "name": "Hotel SaaS - REST API",
    "summary": "Versioned JSON API used by the Next.js front end",
    "version": "19.0.0.4.0",
    "category": "Services/Hotel",
    "license": "LGPL-3",
    "author": "Synergy Tech Solution",
    # The API module depends on every domain module it exposes.
    "depends": ["base", "web", "hotel_base", "hotel_reservation", "hotel_folio"],
    "data": [],
    "installable": True,
    "application": False,
}
