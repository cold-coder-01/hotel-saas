from odoo.tests import TransactionCase, new_test_user


class HotelBaseCase(TransactionCase):
    """One property with two floors, two room types, three rooms and a BAR plan."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.property = cls.env["hotel.property"].create({
            "name": "Test Hotel",
            "code": "TH",
            "company_id": cls.company.id,
            "weekend_nights": "fri_sat",
        })
        cls.floor_1, cls.floor_2 = cls.env["hotel.floor"].create([
            {"name": "Floor 1", "sequence": 1, "property_id": cls.property.id},
            {"name": "Floor 2", "sequence": 2, "property_id": cls.property.id},
        ])
        cls.type_std, cls.type_dlx = cls.env["hotel.room.type"].create([
            {"name": "Standard", "code": "STD", "property_id": cls.property.id,
             "max_adults": 2, "max_children": 1, "base_rate": 3000},
            {"name": "Deluxe", "code": "DLX", "property_id": cls.property.id,
             "max_adults": 2, "max_children": 2, "base_rate": 5000},
        ])
        cls.room_101, cls.room_102, cls.room_201 = cls.env["hotel.room"].create([
            {"name": "101", "property_id": cls.property.id, "floor_id": cls.floor_1.id, "room_type_id": cls.type_std.id},
            {"name": "102", "property_id": cls.property.id, "floor_id": cls.floor_1.id, "room_type_id": cls.type_std.id},
            {"name": "201", "property_id": cls.property.id, "floor_id": cls.floor_2.id, "room_type_id": cls.type_dlx.id},
        ])
        cls.plan_bar = cls.env["hotel.rate.plan"].create({
            "name": "Best Available Rate",
            "code": "BAR",
            "property_id": cls.property.id,
            "line_ids": [
                (0, 0, {"room_type_id": cls.type_std.id, "weekday_price": 3000, "weekend_price": 3300}),
                (0, 0, {"room_type_id": cls.type_dlx.id, "weekday_price": 5000}),
            ],
        })

    @classmethod
    def _user(cls, login, group, company=None):
        company = company or cls.company
        return new_test_user(
            cls.env, login=login, groups=f"hotel_base.{group}",
            company_id=company.id, company_ids=[(6, 0, company.ids)],
        )
