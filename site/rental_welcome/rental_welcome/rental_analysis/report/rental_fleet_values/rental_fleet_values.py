"""Стоимость выбранных автомобилей и их текущие тарифы."""

from rental_welcome.rental_analysis.report.access import require_report_access, selected_documents
from rental_welcome.rental_analysis.report.filters import parse_filters
from rental_welcome.rental_analysis.report.totals import money, report_result


def execute(filters=None):
    require_report_access("Rental Fleet Values", ("Rental Vehicle",))
    conditions = [["name", operator, value] for _, operator, value in parse_filters(filters)]
    columns = [
        {"fieldname": "vehicle", "label": "Автомобиль", "fieldtype": "Link", "options": "Rental Vehicle", "width": 130},
        {"fieldname": "brand", "label": "Марка", "fieldtype": "Data", "width": 130},
        {"fieldname": "model", "label": "Модель", "fieldtype": "Data", "width": 160},
        {"fieldname": "rental_class", "label": "Класс проката", "fieldtype": "Data", "width": 120},
        {"fieldname": "asset_value", "label": "Стоимость автомобиля, ₽", "fieldtype": "Currency", "precision": 0, "width": 190},
        {"fieldname": "daily_rate", "label": "Текущий тариф, ₽ / сутки", "fieldtype": "Currency", "precision": 0, "width": 190},
    ]
    rows = [dict(vehicle=doc.get("name"), brand=doc.get("brand"), model=doc.get("model"),
                 rental_class=doc.get("rental_class"), asset_value=money(doc.get("asset_value")),
                 daily_rate=money(doc.get("daily_rate")))
            for doc in selected_documents("Rental Vehicle", conditions)]
    return report_result("Rental Vehicle", columns, rows, "asset_value", "Количество автомобилей", "Стоимость выбранного автопарка, ₽")
