"""Проверка административных записей, добавленных после начального парка."""

import json
from pathlib import Path
from stat import S_ISREG

from .assets import inspect_png_bytes, validate_working_image
from .publication import _check, _mapping
from .runtime_validation import validate_runtime_record
from .validation import VEHICLE_KEYS, FleetValidationError, database_money, fail, integer


def _set(document, key, value):
    if isinstance(document, dict):
        document[key] = value
    else:
        setattr(document, key, value)


def _rows(document):
    return document.get("photos") if isinstance(document, dict) else document.photos


def _previous(document):
    method = getattr(document, "get_doc_before_save", None)
    old = method() if callable(method) else None
    return _mapping(old) if old else None


def _guard_managed_fields(document, old):
    """Клиент формы не назначает ссылки на управляемые публичные File."""
    doc = _mapping(document)
    for key in ("registration_plate_file", "registration_plate_url"):
        expected = old.get(key) if old else None
        if doc.get(key) not in (None, "", expected):
            fail("Публичные ресурсы назначаются только сервером")
        _set(document, key, expected)
    prior = {_mapping(row).get("view"): _mapping(row) for row in (old or {}).get("photos", [])}
    for row in _rows(document) or []:
        value = _mapping(row)
        previous = prior.get(value.get("view"), {})
        for key in ("public_file", "public_url", "plate_url"):
            expected = previous.get(key)
            if value.get(key) not in (None, "", expected):
                fail("Ссылки публичной фотографии назначаются только сервером")
            if key == "plate_url" and not value.get("plate_corners"):
                expected = None
            _set(row, key, expected)


def runtime_record_from_document(document, *, complete=False):
    doc = _mapping(document)
    result = {key: doc.get(key) for key in VEHICLE_KEYS - {"photos"}}
    for key in ("daily_rate", "asset_value"):
        result[key] = database_money(result[key], key)
    for key in ("modification", "generation"):
        if result[key] == "":
            result[key] = None
    if doc.get("name") not in (None, result["inventory_number"]):
        fail("Системное имя не соответствует инвентарному номеру")
    photos = _rows(document)
    if not isinstance(photos, (list, tuple)):
        fail("Некорректная таблица фотографий")
    result["photos"] = []
    for row in photos:
        photo = _mapping(row)
        corners = photo.get("plate_corners") or None
        if isinstance(corners, str):
            try:
                corners = json.loads(corners)
            except json.JSONDecodeError as exc:
                raise FleetValidationError("Некорректная проекция") from exc
        result["photos"].append({
            "view": photo.get("view"), "caption": photo.get("caption"), "alt": photo.get("alt"),
            "working_source_path": photo.get("working_file"),
            "public_asset_path": photo.get("public_url") or None,
            "source_width": photo.get("source_width"), "source_height": photo.get("source_height"),
            "plate_visible": _check(photo.get("plate_visible", 0), "plate_visible"),
            "plate_asset_path": photo.get("plate_url") or None, "plate_corners": corners,
        })
    return validate_runtime_record(result, complete=complete)


def _working_file(frappe, document, row, *, final_attachment=False, attach_unassigned=False):
    doc = _mapping(document)
    value = _mapping(row)
    url = value.get("working_file")
    if not isinstance(url, str) or not url.startswith("/private/files/"):
        fail("Рабочая фотография должна быть приватным File")
    parent = doc["inventory_number"]
    base = {"file_url": url, "is_private": 1}

    def find(doctype, name, **criteria):
        filters = {**base, "attached_to_doctype": doctype, "attached_to_name": name, **criteria}
        for match in frappe.get_all("File", filters=filters, fields=["name"], limit_page_length=0):
            file = frappe.get_doc("File", match["name"])
            fields = _mapping(file)
            if fields.get("is_folder"):
                continue
            if all(fields.get(key) == value for key, value in filters.items()):
                return file
        return None

    own = find("Rental Vehicle", parent)
    if own is not None:
        return own
    if final_attachment and not attach_unassigned:
        fail("Рабочее изображение не привязано к автомобилю")

    owner = frappe.session.user
    temporary = doc.get("__temporary_name") or getattr(document, "__temporary_name", None)
    if not final_attachment and temporary:
        pending = find("Rental Vehicle", temporary, owner=owner)
        if pending is not None:
            return pending

    # Пустые ссылки могут храниться как SQL NULL или как пустые строки.
    for empty_type, empty_name in ((None, None), ("", ""), ("", None), (None, "")):
        unassigned = find(empty_type, empty_name, owner=owner)
        if unassigned is None:
            continue
        if final_attachment:
            unassigned.attached_to_doctype = "Rental Vehicle"
            unassigned.attached_to_name = parent
            unassigned.save()
        return unassigned
    fail("Рабочее изображение относится к другой записи или пользователю")


def validate_runtime_document(document):
    import frappe

    doc = _mapping(document)
    old = _previous(document)
    if old and old.get("inventory_number") != doc.get("inventory_number"):
        fail("Инвентарный номер сохранённой машины изменять нельзя")
    _guard_managed_fields(document, old)
    photos = _rows(document)
    if not isinstance(photos, (list, tuple)) or len(photos) > 2:
        fail("Допускаются не более двух фотографий")
    contents, hashes = [], set()
    for row in photos:
        value = _mapping(row)
        integer(value.get("view"), "view", 1, 2)
        file = _working_file(frappe, document, row)
        content = file.get_content()
        info = inspect_png_bytes(content)
        _set(row, "source_width", info["width"])
        _set(row, "source_height", info["height"])
        if info["pixel_sha256"] in hashes:
            fail("Два ракурса используют одно рабочее изображение")
        hashes.add(info["pixel_sha256"])
        contents.append((value["view"], content))
    record = runtime_record_from_document(document)
    for photo, (_, content) in zip(record["photos"], sorted(contents), strict=True):
        validate_working_image(record, photo, content)
    published = _check(doc.get("publish_on_website", 0), "publish_on_website")
    if published and len(record["photos"]) != 2:
        fail("Для публикации требуются ровно две фотографии")
    for key in ("inventory_number", "registration_plate", "public_slug"):
        name = frappe.db.get_value("Rental Vehicle", {key: record[key]}, "name")
        if name and name != record["inventory_number"]:
            fail(f"Значение {key} используется другой карточкой")
    return record


def synchronize_runtime_document(document):
    """Вызывается после native-перепривязки вложений при сохранении родителя."""
    import frappe
    from .runtime_media import synchronize_runtime_media

    record = runtime_record_from_document(document)
    contents = []
    rows = sorted(_rows(document), key=lambda row: _mapping(row)["view"])
    for row, photo in zip(rows, record["photos"], strict=True):
        file = _working_file(frappe, document, row, final_attachment=True, attach_unassigned=True)
        content = file.get_content()
        validate_working_image(record, photo, content)
        contents.append(content)
    synchronize_runtime_media(document, record, contents)


def _file_signature(path):
    info = path.stat()
    if not S_ISREG(info.st_mode):
        fail("Ресурс должен быть обычным файлом")
    return (path, info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def _file_read_signature(file):
    import frappe

    area = "private" if file.is_private else "public"
    root = Path(frappe.get_site_path(area, "files")).resolve(strict=True)
    try:
        path = Path(file.get_full_path()).resolve(strict=True)
    except frappe.ValidationError:
        fail("Некорректный путь ресурса автопарка")
    expected = (root / file.file_url.rsplit("/", 1)[-1]).resolve(strict=True)
    if not path.is_relative_to(root) or path != expected:
        fail("Ресурс находится вне разрешённого каталога или не соответствует URL")
    return _file_signature(path)


def _read_unchanged(signature):
    path = signature[0]
    if path.resolve(strict=True) != path:
        fail("Путь ресурса изменился во время проверки")
    content = path.read_bytes()
    if path.resolve(strict=True) != path or _file_signature(path) != signature:
        fail("Ресурс изменился во время проверки")
    return content


# Для каждого автомобиля и ракурса храним только последнюю проверку.
_PLATE_CACHE = {}
_PHOTO_CACHE = {}


def _validated_plate(inventory, signature, plate):
    from .assets import validate_svg
    from .plate_graphics import build_registration_plate

    key = (signature, plate)
    if _PLATE_CACHE.get(inventory) == key:
        return
    raw = _read_unchanged(signature)
    validate_svg(raw)
    if raw != build_registration_plate(plate).encode("utf-8"):
        fail("Графика государственного номера не соответствует карточке")
    _PLATE_CACHE[inventory] = key


def _validated_photo(public_signature, source_signature, inventory, view, brand, model, plate, width, height):
    from .runtime_media import public_png

    key = (inventory, view)
    version = (public_signature, source_signature, brand, model, plate, width, height)
    cached = _PHOTO_CACHE.get(key)
    if cached is not None and cached[0] == version:
        return cached[1]

    record = {"inventory_number": inventory, "brand": brand, "model": model, "registration_plate": plate}
    photo = {"source_width": width, "source_height": height}
    content = _read_unchanged(public_signature)
    info = inspect_png_bytes(content, public=True)
    source = _read_unchanged(source_signature)
    if content != public_png(record, photo, source):
        fail("Публичный снимок отличается от проверенной производной")
    pixels = info["pixel_sha256"]
    _PHOTO_CACHE[key] = (version, pixels)
    return pixels


def validate_runtime_public_assets(document, record):
    """Проверить актуальные связи и локальные файлы без изменений хранилища."""
    import frappe
    from .runtime_validation import runtime_plate_url

    doc = _mapping(document)

    def public_file(name, url):
        if not name or not frappe.db.exists("File", name):
            fail("Публичный ресурс не зарегистрирован в закрытой карточке")
        file = frappe.get_doc("File", name)
        fields = _mapping(file)
        if fields.get("file_url") != url or any(fields.get(k) for k in
                ("is_private", "is_folder", "attached_to_doctype", "attached_to_name", "attached_to_field")):
            fail("Неверная связь публичного ресурса")
        return file

    url = runtime_plate_url(doc.get("registration_plate_url"))
    plate = record["registration_plate"]
    plate_file = public_file(doc.get("registration_plate_file"), url)
    inventory = record["inventory_number"]
    _validated_plate(inventory, _file_read_signature(plate_file), plate)

    rows = {_mapping(row)["view"]: row for row in _rows(document)}
    hashes = set()
    for photo in record["photos"]:
        row = rows[photo["view"]]
        fields = _mapping(row)
        if photo["plate_asset_path"] and photo["plate_asset_path"] != url:
            fail("Проекция ссылается на другой государственный номер")
        public = public_file(fields.get("public_file"), photo["public_asset_path"])
        source = _working_file(frappe, document, row, final_attachment=True)
        pixels = _validated_photo(_file_read_signature(public), _file_read_signature(source),
                                  inventory, photo["view"], record["brand"], record["model"], plate,
                                  photo["source_width"], photo["source_height"])
        if pixels in hashes:
            fail("Два публичных ракурса совпадают")
        hashes.add(pixels)
