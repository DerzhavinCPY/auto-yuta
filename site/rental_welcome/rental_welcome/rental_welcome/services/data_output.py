import json

import frappe
from frappe import _
from frappe.core.doctype.data_export import exporter
from frappe.core.doctype.data_import import data_import
from frappe.desk import query_report, reportview
from frappe.utils import print_format, print_format_generator, weasyprint
from frappe.www import printview

from .native_rpc import guard_rpc

RENTAL_DOCTYPES = (
    "Rental Vehicle", "Rental Vehicle Photo", "Rental Client", "Rental Inquiry", "Rental Deal",
    "Rental Booking Request",
)
RENTAL_REPORTS = ("Rental Fleet Values", "Rental Deal Register")
_DOCTYPE_KEYS = frozenset(name.casefold() for name in RENTAL_DOCTYPES)
_REPORT_KEYS = frozenset(name.casefold() for name in RENTAL_REPORTS)


def _canonical_key(name):
    return name.strip().casefold() if isinstance(name, str) else ""


def is_rental_doctype(name):
    key = _canonical_key(name)
    if not key:
        return False
    if key in _DOCTYPE_KEYS:
        return True
    if name.isascii():
        return False
    canonical = frappe.db.exists("DocType", {"name": name})
    return _canonical_key(canonical) in _DOCTYPE_KEYS


def is_rental_report(name, *, source=None):
    seen = set()
    while key := _canonical_key(name):
        if key in _REPORT_KEYS:
            return True
        if key in seen:
            break
        seen.add(key)
        report = source
        if report is None:
            report = frappe.get_cached_value(
                "Report", name, ("report_type", "ref_doctype", "reference_report"), as_dict=True
            )
        source = None
        if not report:
            break
        if is_rental_doctype(report.get("ref_doctype")):
            return True
        if report.get("report_type") != "Custom Report":
            break
        name = report.get("reference_report")
    return False


def _deny_export():
    raise frappe.PermissionError(_("Выгрузка учётных данных Auto-YUTA доступна только Administrator."))


def _deny_print():
    raise frappe.PermissionError(_("Печать учётных данных Auto-YUTA доступна только Administrator."))


def check_document_print(doc, method=None, print_settings=None):
    if frappe.session.user != "Administrator":
        _deny_print()


def require_report_export(report_name):
    if frappe.session.user != "Administrator" and is_rental_report(report_name):
        _deny_export()


def require_list_export(params):
    if frappe.session.user != "Administrator" and any(
        is_rental_doctype(params.get(key)) for key in ("doctype", "parent_doctype", "parenttype")
    ):
        _deny_export()


def _check_report_export(_arguments):
    require_report_export(frappe.form_dict.get("report_name"))


def _check_list_export(_arguments):
    require_list_export(frappe.form_dict)


def _check_data_export(arguments):
    if frappe.session.user == "Administrator":
        return
    doctype = arguments.get("doctype")
    if isinstance(doctype, list):
        doctype = doctype[0] if doctype else None
    if is_rental_doctype(doctype) or is_rental_doctype(arguments.get("parent_doctype")):
        _deny_export()


def _check_template_export(arguments):
    if frappe.session.user != "Administrator" and (
        arguments.get("export_records") != "blank_template" and is_rental_doctype(arguments["doctype"])
    ):
        _deny_export()


def _check_report_print(arguments):
    if frappe.session.user != "Administrator" and is_rental_report(arguments["report_name"]):
        _deny_print()


def _check_print_doctypes(arguments):
    if frappe.session.user == "Administrator":
        return
    doctype = arguments["doctype"]
    # Batch printing accepts a DocType-to-records mapping or its serialized form.
    if isinstance(doctype, str) and doctype.lstrip().startswith("{"):
        try:
            doctype = json.loads(doctype)
        except json.JSONDecodeError:
            return  # The native endpoint validates malformed input.
    doctypes = doctype if isinstance(doctype, dict) else (doctype,)
    if any(is_rental_doctype(name) for name in doctypes):
        _deny_print()


def _check_print_preview(arguments):
    if frappe.session.user == "Administrator":
        return
    doc = arguments["doc"]
    if isinstance(doc, str) and not arguments.get("name"):
        try:
            doc = json.loads(doc)
        except json.JSONDecodeError:
            return
    doctype = doc.get("doctype") if isinstance(doc, dict) else doc
    if is_rental_doctype(doctype):
        _deny_print()


export_query_report = guard_rpc(query_report.export_query, check=_check_report_export)
export_report_view = guard_rpc(reportview.export_query, check=_check_list_export)
export_data = guard_rpc(exporter.export_data, check=_check_data_export)
download_template = guard_rpc(data_import.download_template, check=_check_template_export)
download_report_pdf = guard_rpc(print_format.download_report_pdf, check=_check_report_print)
download_pdf = guard_rpc(print_format.download_pdf, check=_check_print_doctypes)
download_multi_pdf = guard_rpc(print_format.download_multi_pdf, check=_check_print_doctypes)
download_multi_pdf_async = guard_rpc(print_format.download_multi_pdf_async, check=_check_print_doctypes)
get_html_and_style = guard_rpc(printview.get_html_and_style, check=_check_print_preview)
get_rendered_raw_commands = guard_rpc(printview.get_rendered_raw_commands, check=_check_print_preview)
print_by_server = guard_rpc(print_format.print_by_server, check=_check_print_doctypes)
render_builder_preview = guard_rpc(print_format_generator.render_builder_preview, check=_check_print_doctypes)
download_builder_preview_pdf = guard_rpc(
    print_format_generator.download_builder_preview_pdf, check=_check_print_doctypes
)
download_generator_pdf = guard_rpc(print_format_generator.download_pdf, check=_check_print_doctypes)
download_weasyprint_pdf = guard_rpc(weasyprint.download_pdf, check=_check_print_doctypes)
