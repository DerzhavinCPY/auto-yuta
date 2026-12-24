"""Публичный контракт автомобиля: только разрешённые поля и проверенные ресурсы."""

import json

from .assets import validate_asset_files
from .validation import (ASSET_PREFIX, CLASS_KEYS, PUBLIC_ROOT, SLUG, VEHICLE_KEYS, FleetValidationError,
                         database_money, fail, load_approved, relative_path, source_relative_path, text, validate_record)


def _mapping(value):
    as_dict = getattr(value, "as_dict", None)
    return as_dict() if callable(as_dict) else dict(value)


def _check(value, field):
    if type(value) is bool:
        return value
    if type(value) is int and value in (0, 1):
        return bool(value)
    fail(f"Некорректное поле Check {field}")


def _asset_path(url):
    text(url, "публичный URL")
    if not isinstance(url, str) or not url.startswith(ASSET_PREFIX):
        fail("Некорректный публичный URL")
    return relative_path(url[len(ASSET_PREFIX):], "публичный URL")


def record_from_document(document):
    doc = _mapping(document)
    from .runtime_validation import is_runtime_inventory
    if is_runtime_inventory(doc.get("inventory_number")):
        from .runtime_documents import runtime_record_from_document
        return runtime_record_from_document(document)
    r = {key: doc.get(key) for key in VEHICLE_KEYS - {"photos"}}
    for key in ("daily_rate", "asset_value"):
        r[key] = database_money(r[key], key)
    for key in ("modification", "generation"):
        if r[key] == "":
            r[key] = None
    photos = doc.get("photos")
    if not isinstance(photos, (list, tuple)):
        fail("Нет фотографий автомобиля")
    r["photos"] = []
    for row in photos:
        photo = _mapping(row)
        working = photo.get("working_file")
        text(working, "working_file")
        if not isinstance(working, str) or not working.startswith("/private/files/"):
            fail("Рабочая фотография должна быть приватным File")
        relative_path(working[len("/private/"):], "приватный File")
        corners = photo.get("plate_corners")
        if corners == "":
            corners = None
        if isinstance(corners, str):
            try:
                corners = json.loads(corners)
            except json.JSONDecodeError as exc:
                raise FleetValidationError("Некорректная проекция") from exc
        plate_url = photo.get("plate_url") or None
        view = photo.get("view")
        inventory = r["inventory_number"]
        r["photos"].append({
            "view": view, "caption": photo.get("caption"), "alt": photo.get("alt"),
            "working_source_path": source_relative_path(inventory, view),
            "public_asset_path": _asset_path(photo.get("public_url")),
            "source_width": photo.get("source_width"), "source_height": photo.get("source_height"),
            "plate_visible": _check(photo.get("plate_visible"), "plate_visible"),
            "plate_asset_path": _asset_path(plate_url) if plate_url else None,
            "plate_corners": corners,
        })
    checked = validate_record(r)
    approved = load_approved().get(checked["inventory_number"])
    fixed_fields = VEHICLE_KEYS - {"photos", "daily_rate", "mileage_km"}
    if approved is None or any(checked[k] != approved[k] for k in fixed_fields):
        fail("Характеристики автомобиля отличаются от утверждённого реестра")
    if doc.get("name") not in (None, checked["inventory_number"]):
        fail("Системное имя не соответствует инвентарному номеру")
    return checked


def project_public_vehicle(document, *, public_root=None, verify_assets=True):
    doc = _mapping(document)
    if not _check(doc.get("publish_on_website", 0), "publish_on_website"):
        fail("Автомобиль не опубликован")
    r = record_from_document(doc)
    from .runtime_validation import is_runtime_inventory, runtime_plate_url, validate_runtime_record
    runtime = is_runtime_inventory(r["inventory_number"])
    if runtime:
        r = validate_runtime_record(r, complete=True)
        plate_url = runtime_plate_url(doc.get("registration_plate_url"))
        if verify_assets:
            from .runtime_documents import validate_runtime_public_assets
            validate_runtime_public_assets(document, r)
    elif verify_assets:
        validate_asset_files(r, public_root=public_root or PUBLIC_ROOT, require_registration=True)
    result = {key: r[key] for key in ("public_slug", "brand", "model", "modification", "generation",
        "rental_class", "color", "year", "transmission", "power_hp", "body_type", "mileage_km",
        "registration_plate", "daily_rate")}
    result["class_key"] = CLASS_KEYS[r["rental_class"]]
    result["registration_plate_url"] = plate_url if runtime else (
        f"{ASSET_PREFIX}rental_fleet/vehicles/{result['class_key']}/{r['public_slug']}/registration.svg")
    result["photos"] = [{
        "view": photo["view"], "url": photo["public_asset_path"] if runtime else ASSET_PREFIX + photo["public_asset_path"],
        "alt": photo["alt"], "caption": photo["caption"], "source_width": photo["source_width"],
        "source_height": photo["source_height"], "plate_visible": photo["plate_visible"],
        "plate_url": (photo["plate_asset_path"] if runtime else ASSET_PREFIX + photo["plate_asset_path"]) if photo["plate_asset_path"] else None,
        "plate_corners": photo["plate_corners"],
    } for photo in r["photos"]]
    return result


def validate_filters(filters, *, vehicles=None):
    if not isinstance(filters, dict) or set(filters) - {"class_key", "brand", "body_type"}:
        fail("Неизвестный параметр фильтра")
    rows = list(load_approved().values()) if vehicles is None else vehicles
    allowed = {"class_key": set(CLASS_KEYS.values()), "brand": {r["brand"] for r in rows},
               "body_type": {r["body_type"] for r in rows}}
    result = {}
    for key, value in filters.items():
        if value is None:
            continue
        if not isinstance(value, str):
            fail("Параметр фильтра должен быть строкой")
        value = value.strip()
        if not value:
            continue
        if value not in allowed[key]:
            fail("Недопустимое значение фильтра")
        result[key] = value
    return result


def list_public_vehicles(filters):
    import frappe

    # Это намеренная серверная выборка опубликованной витрины. Права на полный
    # DocType гостю не выдаются; Document никогда не покидает этот сервис.
    rows = frappe.get_all("Rental Vehicle", filters={"publish_on_website": 1},
                          fields=["name", "brand", "body_type", "rental_class"],
                          order_by="public_slug asc", limit_page_length=0)
    try:
        selected = validate_filters(filters, vehicles=rows)
    except FleetValidationError as exc:
        raise frappe.ValidationError(str(exc)) from exc

    result = []
    for row in rows:
        values = {**row, "class_key": CLASS_KEYS.get(row["rental_class"])}
        if any(values[key] != value for key, value in selected.items()):
            continue
        try:
            projected = project_public_vehicle(frappe.get_doc("Rental Vehicle", row["name"]))
        except (FleetValidationError, OSError):
            continue
        if all(projected[key] == value for key, value in selected.items()):
            result.append(projected)
    return sorted(result, key=lambda row: row["public_slug"])


def get_public_vehicle(public_slug):
    import frappe

    if not isinstance(public_slug, str) or not SLUG.fullmatch(public_slug) or len(public_slug) > 140:
        return None
    name = frappe.db.get_value("Rental Vehicle", {"public_slug": public_slug, "publish_on_website": 1}, "name")
    if not name:
        return None
    try:
        return project_public_vehicle(frappe.get_doc("Rental Vehicle", name))
    except (FleetValidationError, OSError):
        return None
