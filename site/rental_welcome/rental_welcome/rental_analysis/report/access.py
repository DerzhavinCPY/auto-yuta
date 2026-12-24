"""Штатные права Frappe для источников закрытых отчётов."""


def require_report_access(report_name, doctypes):
    import frappe

    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw("Для отчёта необходим вход в админку.", frappe.PermissionError)
    if user != "Administrator" and "System Manager" not in frappe.get_roles(user):
        frappe.throw("Отчёт доступен роли System Manager.", frappe.PermissionError)
    report = frappe.get_doc("Report", report_name)
    if report.disabled or (user != "Administrator" and not report.is_permitted()):
        frappe.throw("Нет доступа к отчёту.", frappe.PermissionError)
    for doctype in doctypes:
        for operation in ("read", "report"):
            if not frappe.has_permission(doctype, operation, user=user):
                frappe.throw("Нет прав на исходные данные отчёта.", frappe.PermissionError)


def readable_document(doctype, name):
    """get_doc сам не проверяет права; здесь проверяются и ограничения записи."""
    import frappe

    if not name:
        return None
    try:
        doc = frappe.get_doc(doctype, name)
    except (frappe.DoesNotExistError, frappe.PermissionError):
        return None
    for operation in ("read", "report"):
        if not frappe.has_permission(doctype, operation, doc=doc, user=frappe.session.user):
            return None
    return doc


def selected_documents(doctype, filters):
    """Полная разрешённая выборка имён и повторная проверка каждого документа."""
    import frappe

    names = frappe.get_list(doctype, fields=["name"], filters=filters,
                           order_by="name asc", limit_page_length=0)
    for row in names:
        doc = readable_document(doctype, row.get("name"))
        if doc is not None:
            yield doc
