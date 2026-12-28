#!/usr/bin/env bash
# Build (or rebuild) the hotel_template database that every new tenant is cloned from.
# Runs inside the Odoo container:
#   docker compose -f infra/docker-compose.dev.yml exec odoo bash /mnt/scripts/create_template.sh
set -euo pipefail

CONFIG=${ODOO_CONFIG:-/etc/odoo/odoo.conf}
TEMPLATE=${TEMPLATE_DB:-hotel_template}
# Modules every hotel gets (hotel_account_reports pulls in the OCA report modules).
# Phase 1 still adds hotel_folio, hotel_audit.
MODULES=${TEMPLATE_MODULES:-account,l10n_et,hotel_base,hotel_reservation,hotel_folio,hotel_api,hotel_account_reports}
SCRIPTS_DIR=$(cd "$(dirname "$0")" && pwd)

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

# Pass 1: base only, then country Ethiopia + ETB, so that installing account picks the
# Ethiopian chart of accounts and builds it in ETB.
echo "Creating ${TEMPLATE} (base)"
odoo -c "$CONFIG" -d "$TEMPLATE" -i base --without-demo=True --stop-after-init --no-http
python3 "$SCRIPTS_DIR/configure_template.py" prepare "$TEMPLATE" --config "$CONFIG"

# Pass 2: the hotel modules, then the fiscal year and the build check (fails the build on any problem).
echo "Installing modules: ${MODULES}"
odoo -c "$CONFIG" -d "$TEMPLATE" -i "$MODULES" --without-demo=True --stop-after-init --no-http
python3 "$SCRIPTS_DIR/configure_template.py" finalize "$TEMPLATE" --config "$CONFIG"
echo "Done. Clone tenants with scripts/provision_tenant.py"
