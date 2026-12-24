"""Сделка аренды с серверной фиксацией тарифа и связей."""

from frappe.model.document import Document

from rental_welcome.rental_deals.services.documents import validate_deal_document


class RentalDeal(Document):
    def validate(self):
        validate_deal_document(self)
