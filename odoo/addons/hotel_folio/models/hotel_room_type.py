from odoo import models


class HotelRoomType(models.Model):
    _inherit = "hotel.room.type"

    def _room_night_product_vals(self):
        return {**super()._room_night_product_vals(), "hotel_service_type": "room", "hotel_service_charge": True}

    def _create_room_night_product(self):
        product = super()._create_room_night_product()
        account = self.company_id.sudo().hotel_room_income_account_id
        if account:
            product.sudo().with_company(self.company_id).property_account_income_id = account
        return product
