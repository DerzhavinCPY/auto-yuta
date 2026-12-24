"""Правила изменения сохранённой заявки."""

import re

import frappe
from frappe.model.document import Document

from rental_welcome.rental_inquiries.services import booking


class RentalBookingRequest(Document):
    def on_update(self):
        from rental_welcome.rental_inquiries.services.booking_confirmation import queue_confirmation

        queue_confirmation(self)

    def validate(self):
        # Frappe получает исходный документ с FOR UPDATE в check_if_latest.
        before = self.get_doc_before_save()
        if before is None:
            self._validate_new_request()
        else:
            booking.validate_unchanged(self, before)
            booking.validate_transition(before.status, self.status)
        self.daily_rate_snapshot = booking.normalize_daily_rate(self.daily_rate_snapshot)
        booking.validate_links(self)

    def _validate_new_request(self):
        if self.status != booking.NEW:
            raise booking.BookingError("Новая заявка должна иметь статус «Новая».")
        for field in ("company_name", "comment"):
            self.set(field, self.get(field) or "")
        for field, value in booking.normalize_payload(self).items():
            self.set(field, value)
        if self.flags.booking_public_insert is booking.PUBLIC_INSERT:
            if not re.fullmatch(r"[a-f0-9]{64}", self.token_hash or ""):
                raise booking.BookingError("Не удалось сохранить заявку.")
            if any(self.get(field) for field in ("client", "inquiry", "deal")):
                raise booking.BookingError("Новая заявка не может содержать связи с клиентом или сделкой.")
        else:
            if self.token_hash:
                raise booking.BookingError("Ключ заявки назначается при её подаче на сайте.")
            self.token_hash = None
            rate = frappe.db.get_value(booking.VEHICLE, self.vehicle, "daily_rate")
            if rate is None:
                raise booking.BookingError("Не удалось определить тариф автомобиля.")
            self.daily_rate_snapshot = rate
