"""Подготовка и отправка письма при подтверждении бронирования."""

import logging
from decimal import Decimal, ROUND_HALF_UP
from functools import partial
from pathlib import Path

import frappe
from frappe.email.email_body import EMBED_PATTERN, inline_style_in_html

from rental_welcome.rental_fleet.services.publication import get_public_vehicle
from rental_welcome.rental_fleet.services.runtime_validation import runtime_photo_url
from rental_welcome.rental_fleet.services.validation import (
    ASSET_PREFIX, CLASS_KEYS, PUBLIC_ROOT, SLUG, FleetValidationError,
)

from . import booking
from .booking_pdf import build_confirmation_pdf


_EMAIL_ADDRESS = "mano.3000@mail.ru"
_EMAIL_SENDER = f"Auto-YUTA <{_EMAIL_ADDRESS}>"
_TEMPLATE = "rental_inquiries/templates/emails/booking_confirmation.html"
_WRAPPER = "rental_inquiries/templates/emails/confirmation_wrapper.html"
_INLINE_FILENAME = "booking-car.png"
_PDF_FILENAME = "Подтверждение_брони_Auto-YUTA.pdf"
_DEPOSITS = {
    "Эконом": Decimal(10000), "Комфорт": Decimal(10000),
    "Бизнес": Decimal(20000), "Премиум": Decimal(20000),
}


def _outgoing_account():
    return frappe.db.get_value("Email Account", {
        "email_id": _EMAIL_ADDRESS,
        "enable_outgoing": 1,
        "awaiting_password": 0,
        "always_bcc": ["is", "not set"],
    }, "name")


def _photo_content(vehicle):
    photo = next((photo for photo in vehicle["photos"] if photo["view"] == 1), None)
    if photo is None:
        raise booking.BookingError("Основная публичная фотография автомобиля недоступна.")
    url = photo["url"]
    class_key, slug = vehicle["class_key"], vehicle["public_slug"]
    if class_key not in CLASS_KEYS.values() or not isinstance(slug, str) or not SLUG.fullmatch(slug):
        raise booking.BookingError("Основная публичная фотография автомобиля недоступна.")
    asset = f"rental_fleet/vehicles/{class_key}/{slug}/view-1.png"
    try:
        if url == ASSET_PREFIX + asset:
            root = PUBLIC_ROOT.resolve(strict=True)
            path = root / asset
        else:
            filename = runtime_photo_url(url).removeprefix("/files/")
            public = Path(frappe.get_site_path("public")).resolve(strict=True)
            root = (public / "files").resolve(strict=True)
            if not root.is_relative_to(public):
                raise booking.BookingError("Основная публичная фотография автомобиля недоступна.")
            path = root / filename
        path = path.resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise booking.BookingError("Основная публичная фотография автомобиля недоступна.")
        data = path.read_bytes()
    except (OSError, FleetValidationError):
        raise booking.BookingError("Основная публичная фотография автомобиля недоступна.") from None
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise booking.BookingError("Основная публичная фотография автомобиля недоступна.")
    return data


def _rubles(amount):
    amount = Decimal(str(amount)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return f"{amount:,.0f}".replace(",", " ") + " ₽"


def _template_context(document, vehicle):
    issue = booking._date(document.issue_date, "Дата выдачи")
    returned = booking._date(document.expected_return_date, "Ожидаемая дата возврата")
    days = max(1, (returned - issue).days)
    rate = booking.normalize_daily_rate(document.daily_rate_snapshot)
    name = " ".join(filter(None, (document.customer_name, document.customer_middle_name)))
    vehicle_class = vehicle["rental_class"]
    return {
        "greeting": f"Здравствуйте, {name}!",
        "vehicle_name": f"{vehicle['brand']} {vehicle['model']}",
        "modification": vehicle.get("modification") or "",
        "rental_class": vehicle_class,
        "color": vehicle["color"],
        "registration_plate": vehicle["registration_plate"],
        "issue_date": issue.strftime("%d.%m.%Y"),
        "expected_return_date": returned.strftime("%d.%m.%Y"),
        "daily_rate": _rubles(rate),
        "rental_days": days,
        "planned_amount": _rubles(rate * days),
        "deposit": _rubles(_DEPOSITS[vehicle_class]),
    }


def _queue_matches(queue, account, recipient, reference):
    return (
        queue.reference_doctype == booking.DOCTYPE
        and queue.reference_name == reference
        and queue.email_account == account
        and [row.recipient for row in queue.recipients] == [recipient]
    )


def queue_confirmation(document):
    config = getattr(frappe.local, "conf", {})
    if config.get("auto_yuta_portable") and config.get("mute_emails"):
        return
    before = document.get_doc_before_save()
    if not before or before.status != booking.NEW or document.status != booking.CONFIRMED:
        return
    if document.confirmation_email_queue:
        return

    recipient = booking._normalize_email(document.customer_email)
    account = _outgoing_account()
    if not account:
        raise booking.BookingError("Исходящая почта для подтверждения бронирования не настроена.")
    slug = frappe.db.get_value(booking.VEHICLE, document.vehicle, "public_slug")
    vehicle = get_public_vehicle(slug)
    if not vehicle:
        raise booking.BookingError("Публичная карточка выбранного автомобиля недоступна.")
    photo = _photo_content(vehicle)
    context = _template_context(document, vehicle)
    html = inline_style_in_html(frappe.render_template(_TEMPLATE, context), add_css=False)
    # Frappe распознаёт метки изображения даже в видимом тексте.
    if EMBED_PATTERN.findall(html) != [_INLINE_FILENAME]:
        raise booking.BookingError("Проверьте текстовые данные заявки и автомобиля.")
    try:
        pdf = build_confirmation_pdf(context, photo)
    except Exception as error:
        logging.getLogger(__name__).warning("Не удалось подготовить PDF подтверждения (%s).", type(error).__name__)
        raise booking.BookingError("Не удалось подготовить PDF-подтверждение брони.") from None

    queue = frappe.sendmail(
        recipients=[recipient],
        subject="Auto-YUTA — бронирование подтверждено",
        message=html,
        sender=_EMAIL_SENDER,
        reply_to=_EMAIL_ADDRESS,
        reference_doctype=booking.DOCTYPE,
        reference_name=document.name,
        delayed=True,
        now=False,
        raw_html=False,
        wrapper=_WRAPPER,
        add_css=False,
        with_container=False,
        add_unsubscribe_link=False,
        inline_images=[{"filename": _INLINE_FILENAME, "filecontent": photo}],
        attachments=[{"fname": _PDF_FILENAME, "fcontent": pdf}],
    )
    if not queue or not queue.name or not _queue_matches(queue, account, recipient, document.name):
        raise booking.BookingError("Не удалось подготовить письмо подтверждения.")
    document.db_set("confirmation_email_queue", queue.name, update_modified=False)
    frappe.db.after_commit.add(partial(send_confirmation, queue.name))


def send_confirmation(queue_name):
    try:
        queue = frappe.get_doc("Email Queue", queue_name, for_update=True)
        if queue.reference_doctype != booking.DOCTYPE or not queue.reference_name:
            return
        document = frappe.db.get_value(
            booking.DOCTYPE, queue.reference_name,
            ["customer_email", "confirmation_email_queue"], as_dict=True,
        )
        if not document or document.confirmation_email_queue != queue_name:
            return
        account = _outgoing_account()
        if account and _queue_matches(queue, account, document.customer_email, queue.reference_name):
            queue.send()
    except Exception as error:
        logging.getLogger(__name__).warning("Не удалось отправить письмо подтверждения (%s).", type(error).__name__)
