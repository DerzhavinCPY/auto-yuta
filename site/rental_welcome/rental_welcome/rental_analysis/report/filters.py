"""Фиксированные поля фильтров без пользовательских операторов и SQL."""

from collections.abc import Mapping
from datetime import date
import re


def parse_filters(filters, *, date_fields=(), link_fields=("vehicle",)):
    import frappe

    if filters is None:
        filters = {}
    allowed = set(link_fields) | {f"{field}_{suffix}" for field in date_fields for suffix in ("from", "to")}
    if not isinstance(filters, Mapping) or any(key not in allowed for key in filters):
        frappe.throw("Переданы недопустимые фильтры отчёта.", frappe.ValidationError)
    values = {}
    for key, value in filters.items():
        if value is None:
            continue
        if not isinstance(value, str):
            frappe.throw("Значение фильтра должно быть строкой.", frappe.ValidationError)
        value = value.strip()
        if not value:
            continue
        if "\x00" in value:
            frappe.throw("Недопустимое значение фильтра.", frappe.ValidationError)
        values[key] = value
    conditions = [[field, "=", values[field]] for field in link_fields if field in values]
    for field in date_fields:
        start, end = values.get(field + "_from"), values.get(field + "_to")
        for value in (start, end):
            if value is None:
                continue
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    raise ValueError
                date.fromisoformat(value)
            except ValueError:
                frappe.throw("Дата фильтра должна иметь формат ГГГГ-ММ-ДД.", frappe.ValidationError)
        if start and end and start > end:
            frappe.throw("Начало периода фильтра позже его окончания.", frappe.ValidationError)
        if start:
            conditions.append([field, ">=", start])
        if end:
            conditions.append([field, "<=", end])
    return conditions
