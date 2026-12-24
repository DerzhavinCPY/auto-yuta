"""Выбор и отмена заявки из карточки клиента."""

import frappe
from frappe import _

from rental_welcome.rental_inquiries.services.booking import CANCELLED, DOCTYPE, cancellation_allowed

from .admin_access import require_admin_access


BOOKING_FIELDS = (
    "name", "customer_name", "vehicle", "issue_date", "expected_return_date", "status",
)


def _document_name(value, error):
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise frappe.ValidationError(error)
    return value


def _get_client(client, *, for_update=False):
    name = _document_name(client, _("Укажите клиента."))
    client_doc = frappe.get_doc("Rental Client", name, for_update=for_update)
    client_doc.check_permission("read")
    return client_doc


@frappe.whitelist()
def get_client_bookings(client):
    require_admin_access()
    client_doc = _get_client(client)
    options = {
        "fields": list(BOOKING_FIELDS),
        "order_by": "issue_date desc, name asc",
        "limit": 0,
    }
    linked = frappe.get_list(DOCTYPE, filters={"client": client_doc.name}, **options)
    matching_phone = (
        frappe.get_list(
            DOCTYPE, filters={"client": ["is", "not set"], "phone": client_doc.phone}, **options,
        )
        if client_doc.phone else []
    )
    bookings = {}
    for row in (*linked, *matching_phone):
        bookings.setdefault(row["name"], {field: row.get(field) for field in BOOKING_FIELDS})
    return {"bookings": list(bookings.values())}


@frappe.whitelist(methods=["POST"])
def cancel_client_booking(client, booking):
    require_admin_access()
    booking = _document_name(booking, _("Укажите заявку на бронирование."))
    client_doc = _get_client(client, for_update=True)
    document = frappe.get_doc(DOCTYPE, booking, for_update=True)
    document.check_permission("read")
    document.check_permission("write")

    if document.client:
        belongs_to_client = document.client == client_doc.name
    else:
        belongs_to_client = bool(client_doc.phone) and document.phone == client_doc.phone
    if not belongs_to_client:
        raise frappe.PermissionError(_("Заявка не относится к выбранному клиенту."))

    if document.status != CANCELLED:
        if not cancellation_allowed(document):
            raise frappe.ValidationError(_("Эту заявку нельзя отменить."))
        document.status = CANCELLED
        document.save()
    return {"name": document.name, "status": document.status}
