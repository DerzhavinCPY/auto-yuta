"""Контекст публичной формы бронирования."""

import frappe

from rental_welcome.public_site.views.contacts import CONTACTS
from rental_welcome.public_site.views.vehicles import SLUG, _rate
from rental_welcome.rental_fleet.services.publication import get_public_vehicle


def _set_context(context, title, description):
    context.no_cache = 1
    context.title = f"{title} — Auto-YUTA"
    context.description = description
    context.contact_phone = CONTACTS["mobile_phone"]
    context.contact_phone_href = CONTACTS["mobile_phone_href"]
    context.csrf_token = ""
    if frappe.session.user != "Guest":
        context.csrf_token = frappe.sessions.get_csrf_token()


def get_booking_context(context):
    _set_context(context, "Заявка на бронирование", "Заявка на прокат автомобиля Auto-YUTA.")
    context.vehicle = None
    context.booking_slug = None
    slug = frappe.form_dict.get("car")
    request = getattr(frappe.local, "request", None)
    if request is not None and len(request.args.getlist("car")) != 1:
        return context
    if isinstance(slug, str) and len(slug) <= 140 and SLUG.fullmatch(slug):
        context.booking_slug = slug
        vehicle = get_public_vehicle(slug)
        if vehicle is not None:
            context.vehicle = {
                "public_slug": vehicle["public_slug"],
                "brand": vehicle["brand"],
                "model": vehicle["model"],
                "registration_plate": vehicle["registration_plate"],
                "rate": _rate(vehicle["daily_rate"]),
            }
    return context
