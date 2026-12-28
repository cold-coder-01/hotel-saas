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
        # The property's "today": the web app never uses the browser clock for business dates.
        "business_date": prop._business_date().isoformat(),
    }


def room_payload(room, occupancy="vacant"):
    """`occupancy`: from hotel.room._occupancy_status() (computed once for a whole list)."""
    floor = room.floor_id
    return {
        "id": room.id,
        "number": room.name,
        "status": room_status(room),
        "housekeeping_state": room.housekeeping_state,
        "is_out_of_order": room.is_out_of_order,
        "out_of_order_reason": room.out_of_order_reason or None,
        "out_of_order_until": room.out_of_order_until.isoformat() if room.out_of_order_until else None,
        "occupancy": occupancy,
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


def _date(value):
    return value.isoformat() if value else None


def guest_payload(partner, with_registration):
    """`with_registration` only for Front Desk and above (the fields carry groups=)."""
    payload = {"id": partner.id, "name": partner.name, "phone": partner.phone or None, "email": partner.email or None}
    if with_registration:
        payload.update({
            "nationality": (
                {"id": partner.hotel_nationality_id.id, "code": partner.hotel_nationality_id.code,
                 "name": partner.hotel_nationality_id.name}
                if partner.hotel_nationality_id else None
            ),
            "id_type": partner.hotel_id_type or None,
            "id_number": partner.hotel_id_number or None,
            "registration_missing": partner._hotel_registration_missing(),
        })
    return payload


def reservation_summary(reservation):
    holds = reservation.state in ("confirmed", "checked_in", "checked_out")
    return {
        "id": reservation.id,
        "name": reservation.name,
        "state": reservation.state,
        "source": reservation.source,
        "property": {"id": reservation.property_id.id, "name": reservation.property_id.name},
        "guest": {"id": reservation.partner_id.id, "name": reservation.partner_id.name,
                  "phone": reservation.partner_id.phone or None},
        "arrival_date": _date(reservation.arrival_date),
        "departure_date": _date(reservation.departure_date),
        "nights": reservation.night_count,
        "adults": reservation.adults,
        "children": reservation.children,
        "rooms": [line.room_id.name for line in reservation.line_ids if line.room_id],
        "room_types": [line.room_type_id.code for line in reservation.line_ids],
        # Confirmed: the fixed nightly prices. Draft (and released): today's quote, null if unpriceable.
        "amount_total": reservation.amount_total if holds else reservation._quote(),
        "amount_fixed": holds,
        "currency": reservation.currency_id.name,
    }


def reservation_line_payload(line):
    return {
        "id": line.id,
        "room_type": {"id": line.room_type_id.id, "code": line.room_type_id.code, "name": line.room_type_id.name},
        "room": {"id": line.room_id.id, "number": line.room_id.name} if line.room_id else None,
        "date_from": _date(line.date_from),
        "date_to": _date(line.date_to),
        "nights": line.night_count,
        "amount": line.amount,
    }


def reservation_payload(reservation):
    plan = reservation.rate_plan_id
    return {
        **reservation_summary(reservation),
        "guest": guest_payload(reservation.partner_id, with_registration=True),
        "agency": {"id": reservation.agency_partner_id.id, "name": reservation.agency_partner_id.name}
        if reservation.agency_partner_id else None,
        "external_ref": reservation.external_ref or None,
        "rate_plan": rate_plan_payload(plan),
        "notes": reservation.notes or None,
        "cancel_reason": reservation.cancel_reason or None,
        "checked_in_at": local_iso(reservation.checked_in_at, reservation.property_id.tz),
        "checked_out_at": local_iso(reservation.checked_out_at, reservation.property_id.tz),
        "lines": [reservation_line_payload(line) for line in reservation.line_ids],
        "nights_detail": [
            {"date": _date(night.date), "line_id": night.line_id.id, "price": night.price}
            for night in reservation.night_ids.sorted("date")
        ],
        "actions": reservation._allowed_actions(),
        "business_date": reservation.property_id._business_date().isoformat(),
    }


def block_payload(block):
    return {
        "id": block.id,
        "room": {"id": block.room_id.id, "number": block.room_id.name},
        "date_from": _date(block.date_from),
        "date_to": _date(block.date_to),
        "reason": block.reason,
    }


# --- folios (hotel_folio) ---------------------------------------------------------------------------
# Payments and invoices are read as sudo (staff have no accounting rights); only these fields leave Odoo.

def folio_summary(folio):
    return {
        "id": folio.id,
        "name": folio.name,
        "kind": folio.kind,
        "state": folio.state,
        "reservation": {"id": folio.reservation_id.id, "name": folio.reservation_id.name} if folio.reservation_id else None,
        "bill_to": {"id": folio.partner_id.id, "name": folio.partner_id.name, "is_company": folio.partner_id.is_company},
        "city_ledger": folio.city_ledger,
        "currency": folio.currency_id.name,
        "subtotal": folio.amount_untaxed,
        "service_charge": folio.amount_service_charge,
        "vat": folio.amount_vat,
        "total": folio.amount_total,
        "paid": folio.amount_paid,
        "balance": folio.balance,
        "invoice": {"name": folio.invoice_name} if folio.state == "invoiced" and folio.invoice_name else None,
        "note": folio.note or None,
    }


def folio_line_payload(line):
    return {
        "id": line.id,
        "date": _date(line.date),
        "kind": line.kind,
        "description": line.name,
        "product_id": line.product_id.id,
        "reservation": {"id": line.reservation_id.id, "name": line.reservation_id.name} if line.reservation_id else None,
        "quantity": line.quantity,
        "price_unit": line.price_unit,
        "subtotal": line.price_subtotal,
        "service_charge": line.amount_service_charge,
        "vat": line.amount_vat,
        "total": line.price_total,
        "voided": line.voided,
        "void_reason": line.void_reason or None,
        "transferred_from": line.transferred_from_id.name or None,
        "invoiced": line.invoiced,
    }


def folio_payment_payload(payment):
    journal = payment.journal_id
    return {
        "id": payment.id,
        "date": _date(payment.date),
        "kind": "payment" if payment.payment_type == "inbound" else "refund",
        "method": journal.hotel_payment_method or None,
        "method_name": journal.name,
        "amount": payment.amount,
        "reference": payment.payment_reference or None,
        "number": payment.name or None,
    }


def folio_payload(folio, balance_due=None):
    """The folio with its charges and payments. `balance_due`: what a check-out today would leave to
    pay (balance plus the nights not posted yet); the balance when not given."""
    payments = folio.sudo()._payments()
    return {
        **folio_summary(folio),
        "balance_due": folio.currency_id.round(balance_due) if balance_due is not None else folio.balance,
        "lines": [folio_line_payload(line) for line in folio.line_ids.sorted(lambda l: (l.date, l.id))],
        "payments": [folio_payment_payload(payment) for payment in payments],
    }


def pending_charge_payload(charge):
    night = charge["night"]
    line = night.line_id
    return {
        "date": _date(night.date),
        "room": line.room_id.name or None,
        "room_type": line.room_type_id.name,
        "folio_id": charge["folio"].id,
        "subtotal": charge["price_subtotal"],
        "service_charge": charge["amount_service_charge"],
        "vat": charge["amount_vat"],
        "total": charge["price_total"],
    }
