"""Десятичные значения и итоги только по возвращаемым строкам."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext


def money(value):
    import frappe

    try:
        if isinstance(value, bool) or value is None:
            raise ValueError
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0:
            raise ValueError
        with localcontext() as context:
            context.prec = 38
            rounded = amount.quantize(Decimal(1), rounding=ROUND_HALF_UP)
    except (ValueError, InvalidOperation):
        frappe.throw("В источнике отчёта некорректное денежное значение.", frappe.ValidationError)
    return format(rounded or Decimal(0), ".2f")


def report_result(ref_doctype, columns, rows, amount_field, count_label, amount_label):
    import frappe
    from frappe.desk.query_report import get_filtered_data

    rows = get_filtered_data(ref_doctype, columns, rows, frappe.session.user)
    amount = sum(int(Decimal(row[amount_field])) for row in rows)
    summary = [
        {"label": count_label, "value": len(rows), "datatype": "Int"},
        {"label": amount_label, "value": f"{amount}.00", "datatype": "Currency", "currency": "RUB"},
    ]
    return columns, rows, None, None, summary, True
