"""JSON shapes of the API. Keep them in step with web/src/lib/schemas.ts."""

from datetime import timezone
from zoneinfo import ZoneInfo


def local_iso(value, tz_name):
    """A naive UTC datetime from the ORM as ISO 8601 in `tz_name`, e.g. 2026-12-23T14:05:12+03:00."""
    if not value:
        return None
    return value.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name or "UTC")).isoformat(timespec="seconds")


def room_status(room):
    """Display state: out of order wins over the housekeeping state."""
    return "out_of_order" if room.is_out_of_order else room.housekeeping_state


def property_payload(prop):
    return {
        "id": prop.id,
        "name": prop.name,
        "code": prop.code,
        "company": {"id": prop.company_id.id, "name": prop.company_id.name},
        "currency": prop.currency_id.name,
        "tz": prop.tz,
        "room_count": prop.room_count,
    }


def room_payload(room):
    floor = room.floor_id
    return {
        "id": room.id,
        "number": room.name,
        "status": room_status(room),
        "housekeeping_state": room.housekeeping_state,
        "is_out_of_order": room.is_out_of_order,
        "out_of_order_reason": room.out_of_order_reason or None,
        "property": {"id": room.property_id.id, "name": room.property_id.name},
        "floor": {"id": floor.id, "name": floor.name, "level": floor.sequence} if floor else None,
        "room_type": {"id": room.room_type_id.id, "code": room.room_type_id.code, "name": room.room_type_id.name},
        "max_adults": room.max_adults,
        "max_children": room.max_children,
        # sudo: staff may not read every user record; only the display name is exposed.
        "last_changed_by": room.write_uid.sudo().name or None,
        "last_changed_at": local_iso(room.write_date, room.property_id.tz),
    }


def room_type_payload(room_type, rate):
    return {
        "id": room_type.id,
        "code": room_type.code,
        "name": room_type.name,
        "description": room_type.description or None,
        "max_adults": room_type.max_adults,
        "max_children": room_type.max_children,
        "base_rate": room_type.base_rate,
        "room_count": room_type.room_count,
        "amenities": [{"id": a.id, "name": a.name, "icon": a.icon or None} for a in room_type.amenity_ids],
        "rate": rate,
    }


def rate_plan_payload(plan):
    return {
        "id": plan.id,
        "code": plan.code,
        "name": plan.name,
        "vat_included": plan.vat_included,
        "currency": plan.currency_id.name,
    }
