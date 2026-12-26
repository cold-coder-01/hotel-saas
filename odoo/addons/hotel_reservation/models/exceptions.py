"""Errors the API maps to 409 Conflict (see hotel_api/controllers/common.py)."""

from odoo.exceptions import ValidationError


class RoomUnavailableError(ValidationError):
    """The room is taken (another stay or an out-of-order block) for some of the nights."""


class NoAvailabilityError(ValidationError):
    """A room type has no room left for some of the nights."""
