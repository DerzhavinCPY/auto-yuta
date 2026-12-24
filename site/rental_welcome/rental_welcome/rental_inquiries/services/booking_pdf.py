"""Подтверждение брони в PDF для вложения в письмо."""

from base64 import b64encode
from io import BytesIO

import frappe
from PIL import Image
from pypdf import PdfReader, PdfWriter
from weasyprint import HTML
from weasyprint.urls import FatalURLFetchingError, URLFetcher, URLFetcherResponse


_TEMPLATE = "rental_inquiries/templates/emails/booking_confirmation_pdf.html"
_TITLE = "Подтверждение брони — Auto-YUTA"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_END = b"\x00\x00\x00\x00IEND\xae\x42\x60\x82"
_A4_POINTS = (210 * 72 / 25.4, 297 * 72 / 25.4)


class BookingPdfError(ValueError):
    """PDF не сформирован из ожидаемого шаблона и фотографии."""


def _validate_png(data):
    message = "Не удалось прочитать фотографию для подтверждения брони."
    if (not isinstance(data, bytes) or len(data) > 32 * 1024 * 1024
            or not data.startswith(_PNG_SIGNATURE) or not data.endswith(_PNG_END)):
        raise BookingPdfError(message)
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            if image.width * image.height > 25_000_000:
                raise BookingPdfError(message)
            image.verify()
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise BookingPdfError(message) from None


class _ConfirmationFetcher(URLFetcher):
    def __init__(self, photo_url, photo_bytes):
        super().__init__()
        self.photo_url = photo_url
        self.photo_bytes = photo_bytes

    def fetch(self, url, headers=None):
        if url != self.photo_url:
            raise FatalURLFetchingError("Ресурс отсутствует в шаблоне подтверждения брони.")
        return URLFetcherResponse(url, body=self.photo_bytes, headers={"Content-Type": "image/png"})


def build_confirmation_pdf(context, photo_bytes, *, is_sample=False) -> bytes:
    _validate_png(photo_bytes)
    photo_url = "data:image/png;base64," + b64encode(photo_bytes).decode("ascii")
    values = {**context, "photo_data_uri": photo_url, "is_sample": is_sample}
    markup = frappe.render_template(_TEMPLATE, values)
    try:
        # Непривязанный data: URI направляет даже относительные адреса в проверку загрузчика.
        pdf = HTML(
            string=markup, base_url="data:,", url_fetcher=_ConfirmationFetcher(photo_url, photo_bytes),
        ).write_pdf()
    except FatalURLFetchingError:
        raise BookingPdfError("Шаблон подтверждения брони содержит недопустимый ресурс.") from None

    if not pdf.startswith(b"%PDF-"):
        raise BookingPdfError("Не удалось сформировать PDF подтверждения брони.")
    reader = PdfReader(BytesIO(pdf), strict=True)
    # Новая оболочка переносит страницу без каталога и метаданных исходного PDF.
    writer = PdfWriter()
    if not reader.pages:
        raise BookingPdfError("Не удалось сформировать PDF подтверждения брони.")
    for page in reader.pages:
        dimensions = (float(page.mediabox.width), float(page.mediabox.height))
        if any(abs(actual - expected) > 0.1 for actual, expected in zip(dimensions, _A4_POINTS)):
            raise BookingPdfError("Страницы подтверждения брони должны иметь формат A4.")
        writer.add_page(page)
    if not any(len(page.images) for page in reader.pages):
        raise BookingPdfError("Не удалось встроить фотографию в PDF подтверждения брони.")
    writer.metadata = {"/Title": _TITLE}
    with BytesIO() as output:
        writer.write(output)
        return output.getvalue()
