"""Реестр сохранённых плановых сумм; фактическая оплата не учитывается."""

from rental_welcome.rental_analysis.report.access import readable_document, require_report_access, selected_documents
from rental_welcome.rental_analysis.report.filters import parse_filters
from rental_welcome.rental_analysis.report.totals import money, report_result


def execute(filters=None):
    require_report_access("Rental Deal Register", ("Rental Deal", "Rental Client", "Rental Vehicle", "Rental Inquiry"))
    conditions = parse_filters(filters, link_fields=("client", "vehicle"),
                               date_fields=("issue_date", "expected_return_date"))
    columns = [
        {"fieldname": "deal", "label": "Сделка", "fieldtype": "Link", "options": "Rental Deal", "width": 170},
        {"fieldname": "client", "label": "Клиент", "fieldtype": "Link", "options": "Rental Client", "width": 160},
        {"fieldname": "inquiry", "label": "Обращение", "fieldtype": "Link", "options": "Rental Inquiry", "width": 170},
        {"fieldname": "vehicle", "label": "Автомобиль", "fieldtype": "Link", "options": "Rental Vehicle", "width": 130},
        {"fieldname": "issue_date", "label": "Дата выдачи", "fieldtype": "Date", "width": 120},
        {"fieldname": "expected_return_date", "label": "Ожидаемая дата возврата", "fieldtype": "Date", "width": 190},
        {"fieldname": "daily_rate_snapshot", "label": "Снимок тарифа, ₽ / сутки", "fieldtype": "Currency", "precision": 0, "width": 190},
        {"fieldname": "rental_days", "label": "Дни", "fieldtype": "Int", "width": 80},
        {"fieldname": "planned_amount", "label": "Плановая стоимость, ₽", "fieldtype": "Currency", "precision": 0, "width": 190},
    ]
    rows = []
    for doc in selected_documents("Rental Deal", conditions):
        links = (("Rental Client", "client"), ("Rental Vehicle", "vehicle"), ("Rental Inquiry", "inquiry"))
        if any(readable_document(doctype, doc.get(field)) is None for doctype, field in links):
            continue
        rows.append(dict(deal=doc.get("name"), client=doc.get("client"), inquiry=doc.get("inquiry"),
                         vehicle=doc.get("vehicle"), issue_date=doc.get("issue_date"),
                         expected_return_date=doc.get("expected_return_date"),
                         daily_rate_snapshot=money(doc.get("daily_rate_snapshot")),
                         rental_days=doc.get("rental_days"), planned_amount=money(doc.get("planned_amount"))))
    return report_result("Rental Deal", columns, rows, "planned_amount", "Количество сделок", "Плановая стоимость выбранных сделок, ₽")
