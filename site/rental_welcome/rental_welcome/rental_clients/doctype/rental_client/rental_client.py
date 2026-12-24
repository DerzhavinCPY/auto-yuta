"""Контроллер регистрации клиента."""

import re

import frappe
from frappe.model.document import Document


PHONE_SEPARATORS = str.maketrans("", "", " ()-\u00a0\u202f")


class RentalClient(Document):
    def validate(self):
        user = frappe.session.user
        if user != "Administrator" and (user == "Guest" or "System Manager" not in frappe.get_roles(user)):
            frappe.throw("Доступ к регистрации клиентов запрещён.", frappe.PermissionError)

        for field, label in (
            ("last_name", "Фамилия"),
            ("first_name", "Имя"),
            ("middle_name", "Отчество"),
            ("address", "Адрес"),
        ):
            value = self.get(field)
            if value is not None and not isinstance(value, str):
                frappe.throw(f"Поле «{label}» должно содержать текст.")
            value = value.strip() if value is not None else ""
            if field != "middle_name" and not value:
                frappe.throw(f"Заполните поле «{label}».", frappe.MandatoryError)
            setattr(self, field, value or None)

        self.phone = _normalize_phone(self.get("phone"))
        self.full_name = " ".join(filter(None, (self.last_name, self.first_name, self.middle_name)))


def _normalize_phone(value: str | None) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        frappe.throw("Заполните поле «Телефон».", frappe.MandatoryError)

    if isinstance(value, str):
        number = value.strip().translate(PHONE_SEPARATORS)
        if match := re.fullmatch(r"(?:\+7|[78])?([0-9]{10})", number):
            return f"+7{match[1]}"

    frappe.throw("Введите телефон из 10 цифр или номер с префиксом +7, 7 либо 8.")
