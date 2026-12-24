"""Плановый период аренды и стоимость по зафиксированному тарифу."""

import re
from datetime import date, datetime
from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext

_RUBLE = Decimal(1)
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


class PlanValidationError(ValueError):
    """Некорректная дата, период или денежное значение расчёта."""


def _date(value, label):
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str) and _ISO_DATE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise PlanValidationError(f"{label}: требуется существующая дата в формате ГГГГ-ММ-ДД")


def decimal_rate(value, *, require_whole=False):
    """Тариф в целых рублях; сохранённый снимок проверяется без изменения."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise PlanValidationError("Тариф должен быть положительным числом рублей")
    try:
        rate = Decimal(str(value))
        if not rate.is_finite() or rate <= 0:
            raise PlanValidationError("Тариф должен быть конечным положительным числом")
        with localcontext() as context:
            context.prec = 38
            rounded = rate.quantize(_RUBLE, rounding=ROUND_HALF_UP)
        if require_whole and rate != rounded:
            raise PlanValidationError("Зафиксированный тариф сохранённой сделки нельзя округлять или изменять")
        if rounded == 0:
            raise PlanValidationError("После округления тариф должен составлять не менее одного рубля")
        return rounded
    except DecimalException as exc:
        raise PlanValidationError("Некорректное денежное значение тарифа") from exc


def calculate_plan(issue_date, expected_return_date, daily_rate_snapshot) -> dict:
    """Вернуть число дней и десятичную строку плановой стоимости (не оплату)."""
    issue = _date(issue_date, "Дата выдачи")
    expected = _date(expected_return_date, "Ожидаемая дата возврата")
    if expected < issue:
        raise PlanValidationError("Ожидаемая дата возврата не может быть раньше даты выдачи")
    rate = decimal_rate(daily_rate_snapshot)
    days = max((expected - issue).days, 1)
    with localcontext() as context:
        context.prec = max(28, len(rate.as_tuple().digits) + len(str(days)) + 2)
        amount = rate * Decimal(days)
    return {"rental_days": days, "planned_amount": format(amount, ".2f")}
