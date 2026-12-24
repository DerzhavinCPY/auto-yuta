from __future__ import annotations

import frappe
from frappe import _

from .admin_access import require_admin_access


@frappe.whitelist(methods=["GET", "POST"])
def get_client_history(client: str = "") -> dict:
    require_admin_access()
    if not isinstance(client, str) or not client.strip() or "\x00" in client:
        raise frappe.ValidationError(_("Укажите клиента."))

    client_doc = frappe.get_doc("Rental Client", client)
    client_doc.check_permission("read")
    filters = {"client": client_doc.name}

    inquiries = frappe.get_list(
        "Rental Inquiry",
        filters=filters,
        fields=["name", "creation"],
        order_by="creation desc, name asc",
        limit=0,
    )
    deals = frappe.get_list(
        "Rental Deal",
        filters=filters,
        fields=["name", "vehicle", "issue_date", "expected_return_date"],
        order_by="issue_date desc, name asc",
        limit=0,
    )
    return {
        "client": client_doc.name,
        "inquiries": [dict(inquiry) for inquiry in inquiries],
        "deals": [dict(deal) for deal in deals],
    }
