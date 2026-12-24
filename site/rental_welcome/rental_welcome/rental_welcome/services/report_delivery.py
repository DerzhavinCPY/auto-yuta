import frappe
from frappe import _
from frappe.core.doctype.prepared_report import prepared_report
from frappe.email.doctype.auto_email_report import auto_email_report
from frappe.utils import cint

from .data_output import (
    RENTAL_DOCTYPES,
    RENTAL_REPORTS,
    is_rental_doctype,
    is_rental_report,
    require_list_export,
    require_report_export,
)
from .native_rpc import guard_rpc

_RECORD_FIELDS = {"Prepared Report": "report_name", "Auto Email Report": "report"}
_FILE_REPORT_PARENTS = (*_RECORD_FIELDS, "Report")


def _restricted_report_names():
    names = set(RENTAL_REPORTS)
    names.update(frappe.get_all(
        "Report", filters={"ref_doctype": ("in", RENTAL_DOCTYPES)}, pluck="name"
    ))
    parents = names.copy()
    while parents:
        aliases = frappe.get_all(
            "Report",
            filters={"report_type": "Custom Report", "reference_report": ("in", sorted(parents))},
            pluck="name",
        )
        parents = set(aliases) - names
        names.update(parents)
    return sorted(names)


def _deny_delivery():
    raise frappe.PermissionError(_("Выгрузка отчётов Auto-YUTA доступна только Administrator."))


def _require_delivery(report):
    if frappe.session.user != "Administrator" and is_rental_report(report):
        _deny_delivery()


def _record_report(doctype, name):
    return frappe.db.get_value(doctype, {"name": name}, _RECORD_FIELDS[doctype])


def _protected_attachment(file):
    doctype = file.get("attached_to_doctype")
    name = file.get("attached_to_name")
    if doctype in _RECORD_FIELDS and name:
        return is_rental_report(_record_report(doctype, name))
    if doctype == "Report" and cint(file.get("is_private")):
        # Report View uses the DocType as its default export title.
        return is_rental_doctype(name) or is_rental_report(name)
    return False


def _protected_file(file):
    if _protected_attachment(file):
        return True
    url = file.get("file_url")
    if not isinstance(url, str) or not url.startswith("/private/files/"):
        return False

    # Frappe allows several File records to reference the same private blob.
    attachments = frappe.get_all(
        "File",
        filters={"file_url": url, "attached_to_doctype": ("in", _FILE_REPORT_PARENTS)},
        fields=["attached_to_doctype", "attached_to_name", "is_private"],
        distinct=True,
    )
    return any(_protected_attachment(attachment) for attachment in attachments)


def has_report_output_permission(doc, ptype=None, user=None, debug=False):
    if (user or frappe.session.user) != "Administrator":
        if is_rental_report(doc.get(_RECORD_FIELDS[doc.doctype])):
            # A false result can be overridden by DocShare in the platform permission check.
            _deny_delivery()
    return True


def has_cache_file_permission(doc, ptype=None, user=None, debug=False):
    if (user or frappe.session.user) != "Administrator" and _protected_file(doc):
        _deny_delivery()
    return True


def preserve_report_source(doc, method, *rename_args):
    if frappe.session.user == "Administrator":
        return
    previous = doc
    if method == "before_validate":
        previous = doc.get_doc_before_save()
        fields = ("report_type", "ref_doctype", "reference_report")
        if previous is None or all(previous.get(field) == doc.get(field) for field in fields):
            return
    # Existing files and Custom Report references identify their source by report name.
    if is_rental_report(previous.name, source=previous):
        raise frappe.PermissionError(_(
            "Только Administrator может менять источник, переименовывать или удалять учётный отчёт."
        ))


def enforce_report_output_write(doc, method=None):
    if frappe.session.user == "Administrator":
        return
    field = _RECORD_FIELDS[doc.doctype]
    _require_delivery(doc.get(field))
    if method == "before_validate" and (previous := doc.get_doc_before_save()):
        _require_delivery(previous.get(field))


def enforce_cache_file_write(doc, method=None):
    if frappe.session.user == "Administrator":
        return
    has_cache_file_permission(doc)
    if method == "before_validate" and (previous := doc.get_doc_before_save()):
        has_cache_file_permission(previous)


def _record_query_conditions(doctype, user):
    if (user or frappe.session.user) == "Administrator":
        return
    table = frappe.qb.DocType(doctype)
    return table[_RECORD_FIELDS[doctype]].notin(_restricted_report_names())


def prepared_report_query_conditions(user=None):
    return _record_query_conditions("Prepared Report", user)


def auto_email_report_query_conditions(user=None):
    return _record_query_conditions("Auto Email Report", user)


def cache_file_query_conditions(user=None):
    if (user or frappe.session.user) == "Administrator":
        return

    file = frappe.qb.DocType("File")
    attached = frappe.qb.DocType("File").as_("report_cache")
    report_names = _restricted_report_names()
    conditions = []
    for doctype, field in _RECORD_FIELDS.items():
        table = frappe.qb.DocType(doctype)
        parent_names = frappe.qb.from_(table).select(table.name).where(table[field].isin(report_names))
        conditions.append((attached.attached_to_doctype == doctype) & attached.attached_to_name.isin(parent_names))
    named_export = (
        (attached.attached_to_doctype == "Report")
        & (attached.is_private == 1)
        & attached.attached_to_name.isin([*report_names, *RENTAL_DOCTYPES])
    )
    protected = conditions[0] | conditions[1] | named_export
    protected_names = frappe.qb.from_(attached).select(attached.name).where(protected)
    protected_urls = frappe.qb.from_(attached).select(attached.file_url).where(
        protected & attached.file_url.like("/private/files/%")
    )
    return file.name.notin(protected_names) & (file.file_url.isnull() | file.file_url.notin(protected_urls))


class PreparedReportDelivery:
    def get_prepared_data(self, with_file_name=False):
        _require_delivery(self.report_name)
        return super().get_prepared_data(with_file_name=with_file_name)


class AutoEmailReportDelivery:
    def get_report_content(self):
        _require_delivery(self.report)
        return super().get_report_content()

    def send(self):
        _require_delivery(self.report)
        job = getattr(frappe.local, "job", None)
        if (
            job
            and (self.owner != "Administrator" or self.modified_by != "Administrator")
            and is_rental_report(self.report)
        ):
            # A scheduled worker's Administrator session does not authorize an old user configuration.
            return None
        return super().send()


class PrivateReportCacheFile:
    def is_downloadable(self):
        if frappe.session.user != "Administrator" and _protected_file(self):
            return False
        return super().is_downloadable()

    def get_content(self, encodings=None) -> bytes | str:
        has_cache_file_permission(self)
        return super().get_content(encodings=encodings)


def _check_report(arguments):
    _require_delivery(arguments["report_name"])


def _check_saved_output(doctype, parameter):
    def check(arguments):
        if frappe.session.user != "Administrator":
            _require_delivery(_record_report(doctype, arguments[parameter]))

    return check


def check_prepared_job(method, kwargs):
    if method == "frappe.desk.query_report.run_export_query_job":
        require_report_export((kwargs.get("form_params") or {}).get("report_name"))
        return
    if method == "frappe.desk.reportview.run_report_view_export_job":
        require_list_export(kwargs.get("form_params") or {})
        return

    module = prepared_report.__name__
    if method == f"{module}.generate_report":
        name = kwargs.get("prepared_report")
    elif method == f"{module}.convert_json_to_csv":
        name = kwargs.get("prepared_report_name")
    else:
        return
    if frappe.session.user != "Administrator":
        _require_delivery(_record_report("Prepared Report", name))


make_prepared_report = guard_rpc(prepared_report.make_prepared_report, check=_check_report)
get_reports_in_queued_state = guard_rpc(prepared_report.get_reports_in_queued_state, check=_check_report)
stop_prepared_report = guard_rpc(
    prepared_report.stop_prepared_report, check=_check_saved_output("Prepared Report", "report_name")
)
download_attachment = guard_rpc(
    prepared_report.download_attachment, check=_check_saved_output("Prepared Report", "dn")
)
enqueue_json_to_csv_conversion = guard_rpc(
    prepared_report.enqueue_json_to_csv_conversion,
    check=_check_saved_output("Prepared Report", "prepared_report_name"),
)
download_auto_email = guard_rpc(auto_email_report.download, check=_check_saved_output("Auto Email Report", "name"))
send_auto_email_now = guard_rpc(auto_email_report.send_now, check=_check_saved_output("Auto Email Report", "name"))
