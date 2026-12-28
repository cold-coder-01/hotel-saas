from contextlib import contextmanager
from datetime import date, timedelta
from unittest.mock import patch

from odoo.addons.hotel_base.tests.common import HotelBaseCase
from odoo.addons.hotel_reservation.models.hotel_property import HotelProperty
from odoo.fields import Command
from odoo.tools import mute_logger

from odoo.addons.hotel_reservation.models.exceptions import RoomUnavailableError

# A Monday. The property prices Friday and Saturday nights as weekend nights.
TODAY = date(2027, 1, 4)


def day(offset):
    return TODAY + timedelta(days=offset)


class ReservationCase(HotelBaseCase):
    """HotelBaseCase (Standard: 101, 102 at 3000 / weekend 3300; Deluxe: 201 at 5000) plus a guest
    with a complete registration and one user per role. The business date is fixed (TODAY)."""

    current_today = TODAY

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.startClassPatcher(patch.object(HotelProperty, "_business_date", lambda prop: cls.current_today))
        cls.guest = cls.env["res.partner"].create({
            "name": "Abebe Kebede", "phone": "+251911000000",
            "hotel_nationality_id": cls.env.ref("base.et").id, "hotel_id_type": "fayda", "hotel_id_number": "1234 5678 9012",
        })
        cls.front_desk = cls._user("res_front_desk", "group_hotel_front_desk")
        cls.housekeeping = cls._user("res_housekeeping", "group_hotel_housekeeping")
        cls.manager = cls._user("res_manager", "group_hotel_manager")

    def set_today(self, value):
        """Move the business date for this test only."""
        cls = type(self)
        previous = cls.current_today
        cls.current_today = value
        self.addCleanup(setattr, cls, "current_today", previous)

    def make_reservation(self, arrival=0, nights=2, lines=None, confirm=False, env=None, **vals):
        """A reservation arriving `arrival` days from TODAY. `lines`: room types or (room type, room)."""
        env = env or self.env
        lines = lines if lines is not None else [self.type_std]
        commands = []
        for line in lines:
            room_type, room = line if isinstance(line, tuple) else (line, None)
            commands.append(Command.create({"room_type_id": room_type.id, **({"room_id": room.id} if room else {})}))
        reservation = env["hotel.reservation"].create({
            "property_id": self.property.id, "partner_id": self.guest.id, "rate_plan_id": self.plan_bar.id,
            "arrival_date": day(arrival), "departure_date": day(arrival + nights), "line_ids": commands, **vals,
        })
        if confirm:
            reservation.action_confirm()
        return reservation

    def check_out(self, reservation):
        """Check out. With hotel_folio installed (every hotel has it, and `-u` runs these tests with it
        loaded) check-out also needs the folio paid: pay what it would owe, so these tests keep testing
        the room side."""
        if hasattr(reservation, "_check_out_balances") and reservation.state == "checked_in":
            for folio, balance in reservation._check_out_balances().items():
                if balance > 0:
                    folio.action_register_payment("cash", balance)
        return reservation.action_check_out()

    def assert_holds_consistent(self):
        """holds_inventory never drifts from the reservation status, checked in SQL (not the ORM cache)."""
        self.env.flush_all()
        self.env.cr.execute("""
            SELECT r.name, r.state, o.holds_inventory
              FROM hotel_reservation_line l
              JOIN hotel_room_occupancy o ON o.id = l.occupancy_id
              JOIN hotel_reservation r ON r.id = l.reservation_id
             WHERE o.holds_inventory IS DISTINCT FROM (r.state IN ('confirmed', 'checked_in', 'checked_out'))
                OR o.kind != 'stay'
        """)
        self.assertEqual(self.env.cr.fetchall(), [], "stays whose holds_inventory doesn't match the status")
        self.env.cr.execute("""
            SELECT b.id FROM hotel_room_block b JOIN hotel_room_occupancy o ON o.id = b.occupancy_id
             WHERE NOT o.holds_inventory OR o.kind != 'block' OR o.room_id IS NULL
        """)
        self.assertEqual(self.env.cr.fetchall(), [], "blocks must always hold their room")

    @contextmanager
    def assert_room_taken(self):
        """Expect a RoomUnavailableError; PostgreSQL's rejected statement is logged by odoo.sql_db first."""
        with self.assertRaises(RoomUnavailableError) as error, mute_logger("odoo.sql_db"):
            yield error
