"""Build public pages exclusively from the FLEET publication interface."""

from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
import re

import frappe

from rental_welcome.rental_fleet.services.publication import (
    get_public_vehicle,
    list_public_vehicles,
)

PUBLIC_FIELDS = (
    "public_slug", "brand", "model", "modification", "generation", "class_key",
    "rental_class", "color", "year", "transmission", "power_hp", "body_type",
    "mileage_km", "registration_plate", "registration_plate_url", "daily_rate", "photos",
)
PHOTO_FIELDS = (
    "view", "url", "alt", "caption", "source_width", "source_height",
    "plate_visible", "plate_url", "plate_corners",
)
FILTERS = ("class_key", "brand", "body_type")
CLASS_LABELS = {"economy": "Эконом", "comfort": "Комфорт", "business": "Бизнес", "premium": "Премиум"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def _number(value):
    return f"{value:,d}".replace(",", " ")


def _rate(value):
    with localcontext() as context:
        context.prec = 38
        amount = Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return f"{amount:,.0f}".replace(",", " ")


def _public_copy(row):
    # Explicit copies keep accidental administrative additions out of page contexts.
    public = {key: row[key] for key in PUBLIC_FIELDS}
    public["photos"] = [{key: photo[key] for key in PHOTO_FIELDS} for photo in row["photos"]]
    return public


def _validate_image_url(url, asset_base, *, kind, extension):
    if isinstance(url, str) and (
        (url.startswith(asset_base) and re.fullmatch(rf"[a-z0-9][a-z0-9-]*\.{extension}", url[len(asset_base):]))
        or re.fullmatch(rf"/files/car-{kind}-[0-9a-f]{{32}}(?:[0-9a-f]{{6}})?\.{extension}", url)
    ):
        return
    raise ValueError("Invalid public vehicle image address")


def _present(row):
    public = _public_copy(row)
    slug = public["public_slug"]
    class_key = public["class_key"]
    if not isinstance(slug, str) or not SLUG.fullmatch(slug) or class_key not in CLASS_LABELS:
        raise ValueError("Invalid public vehicle address")
    base = f"/assets/rental_welcome/rental_fleet/vehicles/{class_key}/{slug}/"
    plate_url = public["registration_plate_url"]
    _validate_image_url(plate_url, base, kind="plate", extension="svg")
    for photo in public["photos"]:
        _validate_image_url(photo["url"], base, kind="photo", extension="png")
        if photo["plate_url"] is not None:
            _validate_image_url(photo["plate_url"], base, kind="plate", extension="svg")
    public.update(
        display_name=f"{public['brand']} {public['model']}",
        detail_url=f"/cars/{slug}",
        rate=_rate(public["daily_rate"]),
        mileage=_number(public["mileage_km"]),
        plate_url=plate_url,
    )
    return public


def _safe_json(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            .replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def get_catalog_context(context):
    context.no_cache = 1
    context.title = "Автомобили — Auto-YUTA"
    context.description = "Автомобили Auto-YUTA: фотографии, характеристики, пробег, госномер и индивидуальный тариф проката за сутки."
    context.filter_error = None
    context.vehicles = []
    context.catalog_json = "[]"
    params = dict(frappe.form_dict)
    request = getattr(frappe.local, "request", None)
    if request is not None:
        for key in FILTERS:
            values = request.args.getlist(key)
            if len(values) > 1:
                params[key] = values
    context.filters = {key: value.strip() if isinstance(value, str) else "" for key, value in params.items() if key in FILTERS}
    all_rows = list_public_vehicles({})
    context.filter_options = {
        "class_key": [key for key in CLASS_LABELS if any(row["class_key"] == key for row in all_rows)],
        "brand": sorted({row["brand"] for row in all_rows}),
        "body_type": sorted({row["body_type"] for row in all_rows}),
    }
    context.class_labels = CLASS_LABELS
    try:
        rows = list_public_vehicles(params) if params else all_rows
    except frappe.ValidationError:
        context.filter_error = "Проверьте параметры фильтров: выберите класс, марку и кузов из списка или сбросьте фильтры."
        return context
    context.vehicles = [_present(row) for row in rows]
    context.catalog_json = _safe_json([
        {"public_slug": row["public_slug"], "photo": row["photos"][0]}
        for row in context.vehicles
    ])
    return context


def get_vehicle_context(context):
    context.no_cache = 1
    slug = frappe.form_dict.get("public_slug")
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        frappe.throw("Автомобиль не найден", frappe.DoesNotExistError)
    row = get_public_vehicle(slug)
    if row is None:
        frappe.throw("Автомобиль не найден", frappe.DoesNotExistError)
    public = _present(row)
    context.vehicle = public
    context.title = f"{public['display_name']} — Auto-YUTA"
    modification = f" {public['modification']}" if public["modification"] and public["modification"] not in public["model"] else ""
    context.description = (
        f"{public['display_name']}{modification}, {public['color'].lower()}, {public['year']} год, "
        f"{public['transmission']}, {public['power_hp']} л.с. Пробег {public['mileage']} км. "
        f"Прокат Auto-YUTA — {public['rate']} ₽ в сутки. Госномер {public['registration_plate']}."
    )
    context.gallery_json = _safe_json(public["photos"])
    return context
