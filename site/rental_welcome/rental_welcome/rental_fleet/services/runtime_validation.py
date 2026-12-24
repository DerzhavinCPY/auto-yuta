"""Проверка новых записей автопарка без обращения к базе данных."""

from copy import deepcopy
import re

from .validation import (
    CLASS_KEYS,
    PHOTO_KEYS,
    PLATE,
    SLUG,
    VEHICLE_KEYS,
    fail,
    integer,
    money,
    text,
    validate_corners,
)


_RUNTIME_ID = re.compile(r"(?:09[3-9]|[1-9][0-9]{2,139})")
# Frappe добавляет шесть строчных шестнадцатеричных символов при коллизии имени.
_PUBLIC_NONCE = r"[0-9a-f]{32}(?:[0-9a-f]{6})?"
_PHOTO_URL = re.compile(rf"/files/car-photo-{_PUBLIC_NONCE}\.png")
_PLATE_URL = re.compile(rf"/files/car-plate-{_PUBLIC_NONCE}\.svg")
_PRIVATE_PHOTO_URL = re.compile(r"/private/files/(?!\.)[^/\\%?#:<>|\"*\x00-\x1f\x7f]+\.(?i:png)")
_ADMIN_TEXT = re.compile(
    r"inventory|identifier|инвентар|системн\w*\s+(?:id|номер|имя)|внутренн\w*\s+номер|"
    r"system[\s_-]+(?:id|name)|internal[\s_-]+number|working_source_path|"
    r"(?<!\w)id\s*[:=]|[/\\]private[/\\]|фото для карточки|rental_fleet[/\\]data",
    re.IGNORECASE,
)
_LABELED_ID = re.compile(r"(?<!\w)id\s+([0-9]+)(?!\w)", re.IGNORECASE)
_DIGIT_RUN = re.compile(r"[0-9]+")
_SEED_ID = re.compile(r"0(?:0[1-9]|[1-8][0-9]|9[0-2])")


def is_runtime_inventory(value):
    return isinstance(value, str) and _RUNTIME_ID.fullmatch(value) is not None


def runtime_photo_url(value):
    if not isinstance(value, str) or not _PHOTO_URL.fullmatch(value):
        fail("Некорректный публичный URL нового снимка")
    return value


def runtime_plate_url(value):
    if not isinstance(value, str) or not _PLATE_URL.fullmatch(value):
        fail("Некорректный публичный URL знака нового автомобиля")
    return value


def _contains_number(value, inventory):
    return any(digits.lstrip("0") == inventory.lstrip("0") for digits in _DIGIT_RUN.findall(value))


def _validate_public_scalar(value, key, inventory, *, optional=False):
    value = text(value, key, optional=optional)
    if value is not None and (_ADMIN_TEXT.search(value) or any(
        _contains_number(number, inventory) for number in _LABELED_ID.findall(value)
    )):
        fail(f"В публичном поле {key} найдены административные сведения")
    return value


def _validate_public_text(value, key, vehicle):
    value = _validate_public_scalar(value, key, vehicle["inventory_number"])
    plate = vehicle["registration_plate"]
    for form in (plate, plate.replace(" ", "")):
        value = re.sub(re.escape(form), "", value, flags=re.IGNORECASE)
    if _contains_number(value, vehicle["inventory_number"]) or any(
        _SEED_ID.fullmatch(digits) for digits in _DIGIT_RUN.findall(value)
    ):
        fail("В публичной подписи найден внутренний номер или имя файла")


def _validate_photo(photo, vehicle, *, complete):
    if not isinstance(photo, dict) or set(photo) != PHOTO_KEYS:
        fail("Состав полей фотографии не соответствует схеме")
    integer(photo["view"], "view", 1, 2)
    width = integer(photo["source_width"], "source_width", 1, 20000)
    height = integer(photo["source_height"], "source_height", 1, 20000)
    for key in ("caption", "alt"):
        _validate_public_text(photo[key], key, vehicle)

    source = photo["working_source_path"]
    if not isinstance(source, str) or not _PRIVATE_PHOTO_URL.fullmatch(source):
        fail("Рабочий снимок должен иметь закрытый URL PNG")
    public = photo["public_asset_path"]
    if complete or public is not None:
        runtime_photo_url(public)

    if type(photo["plate_visible"]) is not bool:
        fail("plate_visible должен быть boolean")
    plate, corners = photo["plate_asset_path"], photo["plate_corners"]
    if not photo["plate_visible"] and (plate is not None or corners is not None):
        fail("Проекция на скрытую площадку запрещена")
    if (plate is not None and corners is None) or (complete and corners is not None and plate is None):
        fail("SVG и углы должны присутствовать вместе")
    if plate is not None:
        runtime_plate_url(plate)
    if corners is not None:
        validate_corners(corners, width, height)


def validate_runtime_record(record, *, complete=False):
    """Проверить поля новой машины и вернуть независимую копию."""
    if not isinstance(record, dict) or set(record) != VEHICLE_KEYS:
        fail("Состав полей автомобиля не соответствует схеме")
    result = deepcopy(record)
    inventory = result["inventory_number"]
    if not is_runtime_inventory(inventory):
        fail("Инвентарный номер нового автомобиля должен быть канонической строкой от 093")
    for key in ("brand", "model", "transmission", "body_type"):
        _validate_public_scalar(result[key], key, inventory)
    for key in ("modification", "generation"):
        _validate_public_scalar(result[key], key, inventory, optional=True)
    rental_class = result["rental_class"]
    if not isinstance(rental_class, str) or rental_class not in CLASS_KEYS or result["color"] not in ("Белый", "Чёрный"):
        fail("Неверный класс или цвет")
    year = integer(result["year"], "year", 2024, 2026)
    integer(result["power_hp"], "power_hp", 1)
    integer(result["mileage_km"], "mileage_km", 0, 30000 if year == 2024 else 15000)
    plate = result["registration_plate"]
    if not isinstance(plate, str) or not PLATE.fullmatch(plate):
        fail("Номер должен использовать кириллицу и регион 18")
    for key in ("daily_rate", "asset_value"):
        money(result[key], key)

    slug = result["public_slug"]
    if not isinstance(slug, str) or len(slug) > 140 or not SLUG.fullmatch(slug):
        fail("Небезопасное публичное обозначение")
    if _contains_number(slug, inventory):
        fail("Публичное обозначение содержит внутренний номер")

    photos = result["photos"]
    if not isinstance(photos, list) or len(photos) > 2 or (complete and len(photos) != 2):
        fail("Для публикации требуются ровно две фотографии")
    for photo in photos:
        _validate_photo(photo, result, complete=complete)
    for key in ("view", "working_source_path", "public_asset_path"):
        values = [photo[key] for photo in photos if photo[key] is not None]
        if len(set(values)) != len(values):
            fail(f"У фотографий повторяется значение {key}")
    photos.sort(key=lambda photo: photo["view"])
    return result
