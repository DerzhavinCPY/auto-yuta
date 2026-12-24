"""Приём и сопровождение заявок на бронирование."""

import hashlib
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import frappe
from frappe.utils import today, validate_email_address

from rental_welcome.rental_clients.doctype.rental_client.rental_client import PHONE_SEPARATORS, _normalize_phone
from rental_welcome.rental_fleet.services.publication import get_public_vehicle
from rental_welcome.rental_fleet.services.validation import SLUG


DOCTYPE = "Rental Booking Request"
PUBLIC_INSERT = object()
VEHICLE = "Rental Vehicle"
NEW = "Новая"
CONFIRMED = "Подтверждена"
DECLINED = "Отказ"
CANCELLED = "Отменена"
ISSUED = "Выдана"
TRANSITIONS = {
    NEW: {CONFIRMED, DECLINED, CANCELLED},
    CONFIRMED: {DECLINED, CANCELLED, ISSUED},
    DECLINED: set(),
    CANCELLED: set(),
    ISSUED: set(),
}
VEHICLE_FIELDS = ("brand", "model", "registration_plate")
INPUT_FIELDS = (
    "customer_name", "phone", "issue_date", "expected_return_date",
    "customer_type", "company_name", "comment",
)
CONTACT_FIELDS = ("customer_email", "customer_middle_name")
EMAIL_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
EMAIL_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
SINGLE_EMAIL = re.compile(rf"{EMAIL_ATOM}(?:\.{EMAIL_ATOM})*@{EMAIL_LABEL}(?:\.{EMAIL_LABEL})+")
REQUEST_NOT_FOUND = "Заявка не найдена."


class BookingError(frappe.ValidationError):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.http_status_code = status


def normalize_daily_rate(value):
    message = "Тариф после округления до целого рубля должен быть положительным числом."
    try:
        rate = Decimal(str(value))
        if not rate.is_finite():
            raise InvalidOperation
        rate = rate.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise BookingError(message) from None
    if rate <= 0:
        raise BookingError(message)
    return rate


def _text(value, label, limit, *, required=False, multiline=False):
    if not isinstance(value, str) or len(value) > limit:
        raise BookingError(f"Проверьте поле «{label}».")
    value = value.strip()
    if any((ord(char) < 32 and not (multiline and char in "\n\r\t")) or char in "<>"
           for char in value):
        raise BookingError(f"Проверьте поле «{label}».")
    if required and not value:
        raise BookingError(f"Заполните поле «{label}».")
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _date(value, label):
    if type(value) is date:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise BookingError(f"Проверьте поле «{label}».")


def _normalize_email(value):
    if not isinstance(value, str) or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise BookingError("Введите один корректный адрес электронной почты.")
    value = _text(value, "Электронная почта", 140, required=True)
    if not SINGLE_EMAIL.fullmatch(value):
        raise BookingError("Введите один корректный адрес электронной почты.")
    local, domain = value.rsplit("@", 1)
    normalized = f"{local}@{domain.lower()}"
    if len(local) > 64 or validate_email_address(normalized) != normalized:
        raise BookingError("Введите один корректный адрес электронной почты.")
    return normalized


def _normalize_middle_name(value):
    return _text("" if value is None else value, "Отчество", 140)


def normalize_payload(data):
    if data.get("confirmation_email_queue") not in (None, ""):
        raise BookingError("Ссылка на очередь писем заполняется системой.")
    issue = _date(data.get("issue_date"), "Дата выдачи")
    returned = _date(data.get("expected_return_date"), "Ожидаемая дата возврата")
    if returned < issue:
        raise BookingError("Дата возврата должна быть не раньше даты выдачи.")
    customer_type = _text(data.get("customer_type"), "Тип клиента", 30, required=True)
    if customer_type not in ("Частное лицо", "Организация"):
        raise BookingError("Выберите тип клиента.")
    company = _text(data.get("company_name", ""), "Название организации", 140,
                    required=customer_type == "Организация")
    if company and customer_type == "Частное лицо":
        raise BookingError("Название организации указывается для организации.")
    phone = _text(data.get("phone"), "Телефон", 32, required=True)
    if not re.fullmatch(r"(?:\+7|[78])?[0-9]{10}", phone.translate(PHONE_SEPARATORS)):
        raise BookingError("Введите телефон в формате +7 и десять цифр.")
    phone = _normalize_phone(phone)
    return {
        "issue_date": issue,
        "expected_return_date": returned,
        "customer_name": _text(data.get("customer_name"), "Имя", 140, required=True),
        "customer_email": _normalize_email(data.get("customer_email")),
        "customer_middle_name": _normalize_middle_name(data.get("customer_middle_name")),
        "phone": phone,
        "customer_type": customer_type,
        "company_name": company,
        "comment": _text(data.get("comment", ""), "Комментарий", 1000, multiline=True),
    }


def hash_token(token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise BookingError(REQUEST_NOT_FOUND, 404)
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def find_request(token_hash, *, for_update=False):
    name = frappe.db.get_value(DOCTYPE, {"token_hash": token_hash}, for_update=for_update)
    return frappe.get_doc(DOCTYPE, name, for_update=for_update) if name else None


def read_vehicle(name):
    return frappe.db.get_value(VEHICLE, name, [*VEHICLE_FIELDS, "public_slug"], as_dict=True)


def cancellation_allowed(document):
    return document.status in (NEW, CONFIRMED)


def public_result(document):
    car = read_vehicle(document.vehicle)
    if not car:
        raise BookingError("Сведения об автомобиле недоступны.", 409)
    return {
        "status": document.status,
        "vehicle": {field: car[field] for field in VEHICLE_FIELDS},
        "issue_date": str(document.issue_date),
        "expected_return_date": str(document.expected_return_date),
        "cancellation_allowed": cancellation_allowed(document),
    }


def _existing_result(document, slug, values):
    car = read_vehicle(document.vehicle)
    stored = {field: document.get(field) for field in (*INPUT_FIELDS, *CONTACT_FIELDS)}
    for field in ("company_name", "comment", *CONTACT_FIELDS):
        stored[field] = stored[field] or ""
    for field in ("issue_date", "expected_return_date"):
        stored[field] = _date(stored[field], field)
    if not car or car.public_slug != slug or stored != values:
        raise BookingError("Заявка уже отправлена с другими данными.", 409)
    return public_result(document)


def submit_request(slug, request_token, data):
    token_hash = hash_token(request_token)
    values = normalize_payload(data)
    if not isinstance(slug, str) or len(slug) > 140 or not SLUG.fullmatch(slug):
        raise BookingError("Автомобиль недоступен для бронирования.", 404)
    if existing := find_request(token_hash):
        return _existing_result(existing, slug, values)

    if values["issue_date"] < date.fromisoformat(today()):
        raise BookingError("Дата выдачи должна быть сегодняшней или будущей.")
    if not get_public_vehicle(slug):
        raise BookingError("Автомобиль недоступен для бронирования.", 404)
    vehicle = frappe.db.get_value(
        VEHICLE, {"public_slug": slug, "publish_on_website": 1}, ["name", "daily_rate"],
        as_dict=True, for_update=True,
    )
    if not vehicle:
        raise BookingError("Автомобиль недоступен для бронирования.", 404)
    document = frappe.get_doc({
        "doctype": DOCTYPE, **values, "vehicle": vehicle.name,
        "daily_rate_snapshot": normalize_daily_rate(vehicle.daily_rate), "token_hash": token_hash, "status": NEW,
    })
    document.flags.booking_public_insert = PUBLIC_INSERT
    savepoint = "rental_booking_insert"
    frappe.db.savepoint(savepoint)
    try:
        document.insert(ignore_permissions=True)
    except frappe.UniqueValidationError:
        # После гонки блокирующее чтение видит оригинал даже при прежнем снимке транзакции.
        frappe.db.rollback(save_point=savepoint)
        frappe.clear_last_message()
        existing = find_request(token_hash, for_update=True)
        if existing is None:
            raise
        return _existing_result(existing, slug, values)

    # Сбой подготовки письма оставляет принятую заявку доступной менеджеру.
    confirmation_savepoint = "rental_booking_confirmation"
    frappe.db.savepoint(confirmation_savepoint)
    document.status = CONFIRMED
    try:
        document.save(ignore_permissions=True)
    except Exception as error:
        frappe.db.rollback(save_point=confirmation_savepoint)
        frappe.clear_messages()
        logging.getLogger(__name__).warning(
            "Заявка %s ожидает подтверждения (%s).", document.name, type(error).__name__,
        )
        document = frappe.get_doc(DOCTYPE, document.name)
    return public_result(document)


def get_request(request_token):
    document = find_request(hash_token(request_token))
    if document is None:
        raise BookingError(REQUEST_NOT_FOUND, 404)
    return public_result(document)


def cancel_request(request_token):
    document = find_request(hash_token(request_token), for_update=True)
    if document is None:
        raise BookingError(REQUEST_NOT_FOUND, 404)
    if document.status == CANCELLED:
        return public_result(document)
    if not cancellation_allowed(document):
        raise BookingError("Для отмены этой заявки обратитесь к менеджеру.", 409)
    result = public_result(document)
    document.status = CANCELLED
    document.save(ignore_permissions=True)
    return {**result, "status": CANCELLED, "cancellation_allowed": False}


def validate_transition(previous, current):
    if current not in TRANSITIONS or (current != previous and current not in TRANSITIONS.get(previous, ())):
        raise BookingError("Этот переход статуса заявки недоступен.")


def validate_unchanged(document, before):
    queue, previous_queue = document.get("confirmation_email_queue"), before.get("confirmation_email_queue")
    if queue != previous_queue and not (queue in (None, "") and previous_queue in (None, "")):
        raise BookingError("Ссылка на очередь писем заполняется системой.")
    for field in (*INPUT_FIELDS, "vehicle", "token_hash", "daily_rate_snapshot"):
        current, previous = document.get(field), before.get(field)
        if field in ("issue_date", "expected_return_date"):
            current, previous = _date(current, field), _date(previous, field)
        if field == "daily_rate_snapshot":
            if current is not None and previous is not None:
                current, previous = Decimal(str(current)), Decimal(str(previous))
                if not previous.is_finite() or previous != previous.to_integral_value():
                    raise BookingError("Сохранённый снимок тарифа не является целой суммой. Автоматическое изменение запрещено.")
        if (current or None) != (previous or None):
            raise BookingError("Исходные данные сохранённой заявки менять нельзя.")

    for field, normalize in (
        ("customer_email", _normalize_email), ("customer_middle_name", _normalize_middle_name),
    ):
        current, previous = document.get(field), before.get(field)
        if current == previous or (current in (None, "") and previous in (None, "")):
            continue
        if before.status != NEW:
            raise BookingError("Электронную почту и отчество можно изменить только у новой заявки.")
        setattr(document, field, normalize(current))


def validate_links(document):
    if document.inquiry:
        client = frappe.db.get_value("Rental Inquiry", document.inquiry, "client")
        if not client or (document.client and client != document.client):
            raise BookingError("Обращение должно относиться к клиенту заявки.")

    if document.deal:
        deal = frappe.db.get_value("Rental Deal", document.deal, ["client", "inquiry", "vehicle"], as_dict=True)
        if (not deal or deal.vehicle != document.vehicle
                or (document.client and deal.client != document.client)
                or (document.inquiry and deal.inquiry != document.inquiry)):
            raise BookingError("Сделка должна соответствовать автомобилю, клиенту и обращению заявки.")
