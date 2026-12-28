"""Errors the API maps to 409 Conflict (see hotel_api/controllers/common.py)."""

from odoo.exceptions import ValidationError


class FolioUnsettledError(ValidationError):
    """Check-out (or a master folio's invoice) refused: a folio still has a balance and isn't billed to a
    city-ledger company. `folio_id`, `folio_name` and `balance` tell the front desk what to collect
    (negative: overpaid, refund first)."""

    def __init__(self, message, folio=None, balance=None):
        super().__init__(message)
        self.folio_id = folio.id if folio else None
        self.folio_name = folio.name if folio else None
        self.balance = balance if balance is not None else (folio.balance if folio else None)
