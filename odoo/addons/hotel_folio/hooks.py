def post_init_hook(env):
    """Accounting setup (taxes, accounts, payment journals, service products) for every company that
    already has a chart of accounts; companies that get one later are set up when it loads."""
    env["res.company"].search([("chart_template", "!=", False)])._hotel_folio_setup()
