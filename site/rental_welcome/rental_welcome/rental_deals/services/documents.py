"""Проверки сделки для стандартных сохранений Desk и REST."""

import frappe

from .pricing import PlanValidationError, calculate_plan, decimal_rate


def _require_permission(doctype, ptype, document):
    # Прямой вызов сохраняет User Permissions независимо от document.flags.
    if not frappe.has_permission(doctype, ptype, doc=document):
        raise frappe.PermissionError("Недостаточно прав на связанную запись или сделку")


def validate_deal_document(document):
    """Проверить права/связи и установить расчётные поля до записи в БД."""
    user = frappe.session.user
    if not user or user == "Guest" or (
        user != "Administrator" and "System Manager" not in frappe.get_roles(user)
    ):
        raise frappe.PermissionError("Сделки доступны только администратору")

    previous = None
    if document.is_new():
        _require_permission("Rental Deal", "create", document)
    else:
        previous = document.get_doc_before_save()
        if previous is None:
            previous = frappe.get_doc("Rental Deal", document.name, for_update=True)
        _require_permission("Rental Deal", "write", previous)

    try:
        if previous is not None:
            for field in ("client", "inquiry", "vehicle"):
                if document.get(field) != previous.get(field):
                    raise frappe.ValidationError("Клиента, обращение и автомобиль сохранённой сделки изменять нельзя")
            snapshot = decimal_rate(previous.get("daily_rate_snapshot"), require_whole=True)
            if decimal_rate(document.get("daily_rate_snapshot"), require_whole=True) != snapshot:
                raise frappe.ValidationError("Зафиксированный тариф сохранённой сделки изменять нельзя")

        links = {}
        for field, doctype in (("client", "Rental Client"), ("inquiry", "Rental Inquiry"),
                               ("vehicle", "Rental Vehicle")):
            value = document.get(field)
            if not isinstance(value, str) or not value.strip():
                raise frappe.ValidationError("Необходимо выбрать клиента, обращение и автомобиль")
            linked = frappe.get_doc(doctype, value)
            _require_permission(doctype, "read", linked)
            links[field] = linked

        if links["inquiry"].get("client") != document.get("client"):
            raise frappe.ValidationError("Клиент сделки должен совпадать с клиентом обращения")

        if previous is None:
            snapshot = decimal_rate(links["vehicle"].get("daily_rate"))
        plan = calculate_plan(document.get("issue_date"), document.get("expected_return_date"), snapshot)
    except PlanValidationError as exc:
        raise frappe.ValidationError(str(exc)) from exc

    # Frappe сравнивает set_only_once без преобразования числовых типов.
    document.daily_rate_snapshot = (previous.get("daily_rate_snapshot") if previous is not None
                                    else format(snapshot, ".2f"))
    document.rental_days = plan["rental_days"]
    document.planned_amount = plan["planned_amount"]
