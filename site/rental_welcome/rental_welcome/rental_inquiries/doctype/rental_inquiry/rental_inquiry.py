"""Контроллер зарегистрированного обращения клиента."""

import frappe
from frappe.model.document import Document


class RentalInquiry(Document):
    def validate(self):
        if self.client:
            frappe.get_doc("Rental Client", self.client, check_permission="read")
