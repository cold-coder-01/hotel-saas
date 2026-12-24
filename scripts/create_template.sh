#!/usr/bin/env bash
# Build (or rebuild) the hotel_template database that every new tenant is cloned from.
# Runs inside the Odoo container:
#   docker compose -f infra/docker-compose.dev.yml exec odoo bash /mnt/scripts/create_template.sh
set -euo pipefail

CONFIG=${ODOO_CONFIG:-/etc/odoo/odoo.conf}
TEMPLATE=${TEMPLATE_DB:-hotel_template}
# Modules every hotel gets. Phase 1 still adds account, l10n_et, hotel_reservation, hotel_folio, hotel_audit.
MODULES=${TEMPLATE_MODULES:-hotel_api,hotel_base}

if [[ "${1:-}" == "--rebuild" ]]; then
  echo "Dropping ${TEMPLATE}..."
  python3 - "$CONFIG" "$TEMPLATE" <<'PY'
import sys
from odoo.tools import config
from odoo.service import db
config.parse_config(["-c", sys.argv[1]], setup_logging=True)
config["list_db"] = True  # admin script only; the server keeps list_db = False
if db.exp_db_exist(sys.argv[2]):
    db.exp_drop(sys.argv[2])
PY
fi

echo "Creating ${TEMPLATE} with modules: ${MODULES}"
odoo -c "$CONFIG" -d "$TEMPLATE" -i "$MODULES" --without-demo=True --stop-after-init --no-http
echo "Done. Clone tenants with scripts/provision_tenant.py"
