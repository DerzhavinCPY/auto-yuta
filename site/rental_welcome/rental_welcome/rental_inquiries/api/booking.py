"""Публичные POST-методы приёма, просмотра и отмены заявки."""

import json
from functools import wraps
from inspect import signature

import frappe
from frappe.rate_limiter import rate_limit
from werkzeug.wrappers import Response

from rental_welcome.rental_inquiries.services import booking


def _failure(message, status):
    return Response(
        json.dumps({"message": message}, ensure_ascii=False),
        status=status,
        mimetype="application/json",
        headers={"Cache-Control": "no-store"},
    )


def _endpoint(limit):
    def decorate(function):
        parameters = signature(function)
        limited = rate_limit(limit=limit, seconds=60, methods=["POST"], ip_based=True)(function)

        @wraps(function)
        def guarded(*args, **kwargs):
            request = frappe.request
            if request.method != "POST":
                return _failure("Используйте запрос POST.", 405)
            if request.mimetype != "application/json" or request.args:
                return _failure("Отправьте параметры в теле запроса JSON.", 400)
            if request.headers.get("Origin") != request.host_url.rstrip("/"):
                return _failure("Источник запроса не разрешён.", 403)
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return _failure("Проверьте параметры запроса.", 400)
            try:
                parameters.bind(**data)
            except TypeError:
                return _failure("Проверьте параметры запроса.", 400)

            frappe.local.response_headers["Cache-Control"] = "no-store"
            try:
                return limited(**data)
            except booking.BookingError as error:
                frappe.db.rollback()
                return _failure(str(error), error.http_status_code)
            except frappe.RateLimitExceededError:
                return _failure("Слишком много запросов. Повторите попытку позже.", 429)
            except Exception as error:
                frappe.db.rollback()
                frappe.logger("rental_booking").error("Ошибка обработки заявки (%s)", type(error).__name__)
                return _failure("Не удалось обработать заявку. Повторите попытку позже.", 500)

        # Значения проверяются самим методом. Frappe не должен менять исходный JSON.
        return frappe.whitelist(allow_guest=True, methods=["POST"], xss_safe=True)(guarded)
    return decorate


@_endpoint(limit=6)
def submit_request(public_slug, customer_name, phone, issue_date, expected_return_date,
                   customer_type, request_token, customer_email, customer_middle_name="",
                   company_name="", comment="", website=""):
    if not isinstance(website, str) or website:
        raise booking.BookingError("Не удалось обработать заявку.")
    return booking.submit_request(public_slug, request_token, {
        "customer_name": customer_name,
        "customer_email": customer_email,
        "customer_middle_name": customer_middle_name,
        "phone": phone,
        "issue_date": issue_date,
        "expected_return_date": expected_return_date,
        "customer_type": customer_type,
        "company_name": company_name,
        "comment": comment,
    })


@_endpoint(limit=30)
def get_request(request_token):
    return booking.get_request(request_token)


@_endpoint(limit=10)
def cancel_request(request_token):
    return booking.cancel_request(request_token)
