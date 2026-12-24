"""Скачивание видимой таблицы админки с повторной проверкой исходных данных."""

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
import json
import re

import frappe

from .admin_access import require_admin_access


LISTS = frozenset(("Rental Vehicle", "Rental Client", "Rental Inquiry", "Rental Deal", "Rental Booking Request"))
REPORTS = {"Rental Deal Register": ("Rental Deal", "deal"), "Rental Fleet Values": ("Rental Vehicle", "vehicle")}
EXCLUDED = frozenset(("token_hash", "confirmation_email_queue", "_comments", "_liked_by", "_assign"))
NON_SCALAR = frozenset(("Table", "Table MultiSelect", "Password", "Attach", "Attach Image", "HTML", "Code", "JSON"))
TITLES = {"Rental Vehicle": "Автомобили", "Rental Client": "Клиенты", "Rental Inquiry": "Обращения",
          "Rental Deal": "Сделки", "Rental Booking Request": "Брони",
          "Rental Deal Register": "Реестр сделок", "Rental Fleet Values": "Стоимость автопарка"}


def _invalid(message="Проверьте параметры выгрузки таблицы."):
    raise frappe.ValidationError(message)


def _sequence(value, limit):
    if not isinstance(value, list) or len(value) > limit or any(
        not isinstance(item, str) or not item or len(item) > 140 or any(ord(c) < 32 for c in item)
        for item in value
    ) or len(set(value)) != len(value):
        _invalid()
    return value


def project(columns, rows, fields, row_names, key):
    lookup = {column["fieldname"]: column for column in columns if not column.get("hidden")}
    if any(field not in lookup or field in EXCLUDED for field in fields):
        raise frappe.PermissionError("Один из выбранных столбцов недоступен для этой выгрузки.")
    source = {row[key]: row for row in rows}
    if len(source) != len(rows) or any(name not in source for name in row_names):
        raise frappe.PermissionError("Состав таблицы изменился или записи недоступны. Обновите таблицу.")
    return [lookup[field] for field in fields], [[source[name].get(field) for field in fields] for name in row_names]


def _permitted_columns(doctype):
    from frappe.model import get_permitted_fields

    if not frappe.has_permission(doctype, "read"):
        raise frappe.PermissionError("Нет права чтения таблицы.")
    meta = frappe.get_meta(doctype)
    columns = {}
    labels = {"name": "ID", "creation": "Создано", "modified": "Изменено", "owner": "Автор записи",
              "modified_by": "Изменил", "docstatus": "Статус документа", "_user_tags": "Метки"}
    for field in get_permitted_fields(doctype, user=frappe.session.user, permission_type="read", ignore_virtual=True):
        df = meta.get_field(field)
        if field in EXCLUDED or (df and (df.hidden or df.fieldtype in NON_SCALAR)):
            continue
        columns[field] = {"fieldname": field, "label": (df.label if df else labels.get(field, field)),
                          "fieldtype": (df.fieldtype if df else "Data"),
                          "options": (df.options if df else None)}
    return columns


def _conditions(conditions, doctype, permitted):
    if conditions is None:
        return []
    if not isinstance(conditions, list) or len(conditions) > 64:
        _invalid()
    result = []
    for condition in conditions:
        if not isinstance(condition, (list, tuple)) or len(condition) not in (3, 4):
            _invalid()
        if len(condition) == 4:
            if condition[0] != doctype:
                _invalid("Связанные и дочерние таблицы требуют отдельной выгрузки.")
            condition = condition[1:]
        if condition[0] not in permitted:
            raise frappe.PermissionError("Поле фильтра недоступно.")
        result.append(list(condition))
    return result


def _list_source(request):
    doctype = request["name"]
    permitted = _permitted_columns(doctype)
    fields = request["fields"]
    if any(field not in permitted for field in fields):
        raise frappe.PermissionError("Столбец недоступен для выгрузки.")
    filters = _conditions(request.get("filters"), doctype, permitted)
    or_filters = _conditions(request.get("or_filters"), doctype, permitted)
    if not request["row_names"]:
        return list(permitted.values()), [], "name"
    rows = frappe.get_list(doctype, fields=list(dict.fromkeys(["name", *fields])),
                           filters=[*filters, ["name", "in", request["row_names"]]],
                           or_filters=or_filters, limit_page_length=0)
    for row in rows:
        if not frappe.has_permission(doctype, "read", doc=frappe.get_doc(doctype, row["name"])):
            raise frappe.PermissionError("Одна из записей недоступна.")
    return list(permitted.values()), rows, "name"


def _report_source(request):
    name = request["name"]
    doctype, key = REPORTS[name]
    permitted = _permitted_columns(doctype)
    filters = request.get("filters") or {}
    if not isinstance(filters, dict) or request.get("or_filters"):
        _invalid()
    if name == "Rental Deal Register":
        from rental_welcome.rental_analysis.report.rental_deal_register.rental_deal_register import execute
    else:
        from rental_welcome.rental_analysis.report.rental_fleet_values.rental_fleet_values import execute
    columns, rows, *_ = execute(filters)
    columns = [column for column in columns
               if ("name" if column["fieldname"] == key else column["fieldname"]) in permitted]
    return columns, rows, key


def _cell(value, column):
    if value is None or value == "":
        return None
    kind = column.get("fieldtype")
    if kind == "Date":
        from frappe.utils import getdate
        return getdate(value)
    if kind == "Datetime":
        from frappe.utils import get_datetime
        return get_datetime(value)
    if kind in ("Currency", "Int", "Check"):
        amount = Decimal(str(value))
        if not amount.is_finite():
            _invalid("В таблице некорректное число.")
        return int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if kind in ("Float", "Percent"):
        amount = Decimal(str(value))
        if not amount.is_finite():
            _invalid("В таблице некорректное число.")
        return float(amount)
    if column["fieldname"] == "_user_tags":
        try:
            tags = json.loads(value)
            if isinstance(tags, list) and all(isinstance(tag, str) for tag in tags):
                return ", ".join(tags)
        except (TypeError, ValueError):
            pass
    if not isinstance(value, (str, int, float, bool, date, datetime)):
        _invalid("Тип ячейки не поддерживается.")
    return value


def _client_names(columns, data):
    indexes = [index for index, column in enumerate(columns)
               if column.get("fieldtype") == "Link" and column.get("options") == "Rental Client"]
    names = {row[index] for row in data for index in indexes if row[index]}
    if not names:
        return data
    if "full_name" not in _permitted_columns("Rental Client"):
        raise frappe.PermissionError("Нет права чтения ФИО клиента.")
    clients = frappe.get_list("Rental Client", fields=["name", "full_name"],
                              filters=[["name", "in", sorted(names)]], limit_page_length=0)
    titles = {client["name"]: client.get("full_name") for client in clients}
    if names != set(titles):
        raise frappe.PermissionError("Один из клиентов недоступен. Обновите таблицу.")
    for name in names:
        if not frappe.has_permission("Rental Client", "read", doc=frappe.get_doc("Rental Client", name)):
            raise frappe.PermissionError("Один из клиентов недоступен. Обновите таблицу.")
        if not isinstance(titles[name], str) or not titles[name].strip():
            _invalid("У клиента не заполнено ФИО. Обновите данные перед выгрузкой.")
    return [[titles.get(value, value) if index in indexes else value
             for index, value in enumerate(row)] for row in data]


def workbook(columns, data, title):
    import xlsxwriter
    from frappe.utils.xlsxutils import make_xlsx

    output = BytesIO()
    book = xlsxwriter.Workbook(output, {"in_memory": True, "strings_to_formulas": False,
                                       "strings_to_urls": False, "strings_to_numbers": False})
    book.set_properties({"title": "Auto-YUTA: " + title, "author": "", "company": "", "comments": ""})
    styles = {"styles": [{"num_format": "#,##0"}, {"num_format": "dd.mm.yyyy"},
                         {"bold": True, "bg_color": "#ECEFF2"}, {"num_format": "dd.mm.yyyy hh:mm"}],
              "row_styles": {0: [2]}, "column_styles": {}}
    for index, column in enumerate(columns):
        if column.get("fieldtype") in ("Currency", "Int", "Check"):
            styles["column_styles"][index] = [0]
        elif column.get("fieldtype") == "Date":
            styles["column_styles"][index] = [1]
        elif column.get("fieldtype") == "Datetime":
            styles["column_styles"][index] = [3]
    matrix = [[column.get("label") or column["fieldname"] for column in columns]]
    matrix.extend([_cell(value, column) for value, column in zip(row, columns, strict=True)] for row in data)
    try:
        make_xlsx(matrix, "Data Export", wb=book,
                  column_widths=[min(45, max(20, len(str(c.get("label") or c["fieldname"])) + 4)) for c in columns],
                  styles=styles)
        sheet = book.worksheets()[0]
        sheet.freeze_panes(1, 0)
        sheet.autofilter(0, 0, len(matrix) - 1, len(columns) - 1)
    finally:
        book.close()
    return output.getvalue()


def build_export(payload):
    require_admin_access()
    if isinstance(payload, str):
        if len(payload) > 2_000_000:
            _invalid("Слишком большой объём выгрузки. Уточните фильтр.")
        payload = frappe.parse_json(payload)
    if not isinstance(payload, dict) or set(payload) - {"view", "name", "fields", "row_names", "filters", "or_filters"}:
        _invalid()
    if not isinstance(payload.get("name"), str):
        _invalid()
    fields = _sequence(payload.get("fields"), 50)
    names = _sequence(payload.get("row_names"), 10000)
    if not fields or any(not re.fullmatch(r"[a-z_][a-z0-9_]*", field) for field in fields):
        _invalid("Не выбраны допустимые столбцы.")
    if payload.get("view") == "report" and payload.get("name") in REPORTS:
        source = _report_source(payload)
    elif payload.get("view") == "list" and payload.get("name") in LISTS:
        source = _list_source(payload)
    else:
        raise frappe.PermissionError("Эта таблица не поддерживает выгрузку Auto-YUTA.")
    columns, data = project(source[0], source[1], fields, names, source[2])
    data = _client_names(columns, data)
    title = TITLES[payload["name"]]
    return "Auto-YUTA_" + title.replace(" ", "_"), workbook(columns, data, title)


@frappe.whitelist(methods=["POST"])
def download(payload):
    from urllib.parse import quote
    from werkzeug.wrappers import Response

    filename, content = build_export(payload)
    disposition = "attachment; filename=\"Auto-YUTA_export.xlsx\"; filename*=UTF-8''" + quote(filename + ".xlsx", safe="")
    return Response(content, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": disposition})
