"""Публикация производных файлов автомобилей, добавленных через Desk."""
import hashlib
import re
import struct
from uuid import uuid4

from .access import require_fleet_administrator
from .assets import inspect_png_bytes, validate_working_image
from .plate_graphics import build_registration_plate
from .validation import fail


EXT = {"photo": "png", "plate": "svg"}
PRIVATE_KEYS = {b"Identifier", b"InventoryNumber"}
TEXT = {b"tEXt", b"iTXt", b"zTXt"}
PUBLIC_TEXT_FIELDS = frozenset({
    "project", "vehiclemodel", "registrationplate",
    "copyright", "license", "licenseurl",
    "attribution", "credit", "rights", "usageterms", "source", "sourceurl",
})
# Только блоки с проверяемым назначением. Неизвестные контейнеры не публикуются.
PNG_CHUNKS = TEXT | {b"IHDR", b"IDAT", b"IEND", b"pHYs", b"cHRM", b"gAMA",
                     b"sRGB", b"bKGD", b"sBIT", b"PLTE"}


def _prepare_png(record, photo, content):
    original = validate_working_image(record, photo, content)
    result = bytearray(content[:8])
    offset = 8
    while offset < len(content):
        size = struct.unpack_from(">I", content, offset)[0]
        kind = content[offset + 4:offset + 8]
        end = offset + size + 12
        if kind not in PNG_CHUNKS:
            fail("Публичная копия содержит непроверенный контейнер PNG")
        payload = content[offset + 8:end - 4]
        key = payload.split(b"\0", 1)[0] if kind in TEXT else None
        if key not in PRIVATE_KEYS:
            if kind == b"iTXt":
                parts = payload[len(key) + 3:].split(b"\0", 2)
                if len(parts) != 3 or parts[0] or parts[1]:
                    fail("Непроверенные дополнительные поля iTXt")
            result.extend(content[offset:end])
        offset = end
    raw = bytes(result)
    public = inspect_png_bytes(raw, public=True)
    pattern = r"(?<![0-9])" + re.escape(record["inventory_number"]) + r"(?![0-9])"
    for key, value in public["metadata"].items():
        if key.casefold() not in PUBLIC_TEXT_FIELDS:
            fail("Непроверенное текстовое поле PNG: публикация отклонена")
        if key in ("Project", "RegistrationPlate", "VehicleModel"):
            continue
        metadata = (key + " " + value).casefold()
        if (re.search(pattern, metadata) or any(t in metadata for t in
                ("inventorynumber", "identifier"))):
            fail("Текстовые метаданные содержат внутренние сведения")
    if any(original[k] != public[k] for k in ("pixel_sha256", "alpha_sha256")):
        fail("Изменились пиксели публичной копии")
    return raw, public["pixel_sha256"]


def public_png(record, photo, content):
    raw, _ = _prepare_png(record, photo, content)
    return raw


def _url_matches(url, kind, nonce=r"[0-9a-f]{32}"):
    return isinstance(url, str) and re.fullmatch(
        rf"/files/car-{kind}-{nonce}(?:[0-9a-f]{{6}})?\.{EXT[kind]}", url) is not None


def _unattached(file):
    return not any(file.get(field) for field in
                   ("is_private", "is_folder", "attached_to_doctype", "attached_to_name", "attached_to_field"))


def _old_file(frappe, name, url, kind):
    if not name or not _url_matches(url, kind) or not frappe.db.exists("File", name):
        return None
    file = frappe.get_doc("File", name)
    if _unattached(file) and file.file_url == url:
        return file
    return None


def _store(frappe, old, content, kind):
    if old:
        current = old.get_content()
        if (current.encode() if isinstance(current, str) else current) == content:
            return old
    nonce = uuid4().hex
    file = frappe.get_doc({"doctype": "File", "is_private": 0, "content": content,
                           "file_name": f"car-{kind}-{nonce}.{EXT[kind]}"})
    queue = frappe.db.after_rollback
    start = len(queue)
    try:
        file.insert()
    except Exception as original:
        if file.file_url and not file.flags.get("new_file") and "original_content" not in file.flags:
            from .importer import RollbackStorageUncertain
            raise ExceptionGroup("Не подтверждено состояние записи File",
                                 [original, RollbackStorageUncertain(file.file_url)]) from None
        raise
    finally:
        # При дедупликации Frappe регистрирует on_rollback также для чужого blob.
        # Нельзя запускать его при частичном или полном откате.
        own_blob = (file.flags.get("new_file") and "original_content" not in file.flags
                    and _unattached(file) and _url_matches(file.file_url, kind, nonce))
        cleanup = None
        for callback in queue.cut(start):
            if callback != file.on_rollback:
                queue.add(callback)
            elif own_blob and cleanup is None:
                cleanup = _blob_cleanup(frappe, file, hashlib.sha256(content).digest())
                queue.add(cleanup)
    if not _unattached(file) or not _url_matches(file.file_url, kind, nonce):
        fail("Хранилище вернуло сторонний URL для публичной копии")
    return file


def _save_fields(frappe, doc, fields):
    if any(doc.get(key) != value for key, value in fields.items()):
        frappe.db.set_value(doc.doctype, doc.name, fields, update_modified=False)
        doc.update(fields)


def _referenced(frappe, file):
    refs = (("Rental Vehicle", "registration_plate_file", file.name),
            ("Rental Vehicle", "registration_plate_url", file.file_url),
            ("Rental Vehicle Photo", "public_file", file.name),
            ("Rental Vehicle Photo", "public_url", file.file_url),
            ("Rental Vehicle Photo", "plate_url", file.file_url))
    return any(frappe.db.exists(dt, {key: value}) for dt, key, value in refs)


def _blob_cleanup(frappe, file, digest):
    # Отдельный File без content читает фактические байты, даже после отката
    # строки БД. Иначе File.get_content() возвращает исходный буфер загрузки.
    path = frappe.get_doc({"doctype": "File", "name": file.name, "file_url": file.file_url,
                           "file_name": file.file_url.rsplit("/", 1)[1], "is_private": 0})

    def delete_confirmed_blob():
        if frappe.db.exists("File", {"file_url": path.file_url}) or _referenced(frappe, path):
            return
        try:
            actual = path.get_content(encodings=[])
        except FileNotFoundError:
            return
        if hashlib.sha256(actual).digest() == digest:
            path.delete_file_data_content()

    return delete_confirmed_blob


def _remove_unused(frappe, file):
    if _referenced(frappe, file) or frappe.db.exists(
            "File", {"file_url": file.file_url, "name": ["!=", file.name]}):
        return
    if file.get("thumbnail_url"):
        fail("Обнаружена дополнительная миниатюра File: требуется проверка")
    content = file.get_content(encodings=[])
    if hashlib.md5(content, usedforsecurity=False).hexdigest() != file.content_hash:
        fail("Содержимое File изменилось вне карточки")
    digest = hashlib.sha256(content).digest()

    # Требуется проверка ссылок на URL после commit. Штатный обработчик File
    # сравнивает только content_hash, общий даже для физически разных путей.
    queue = frappe.db.after_commit
    start = len(queue)
    frappe.delete_doc("File", file.name, ignore_permissions=True)
    replaced = 0
    for callback in queue.cut(start):
        owner = getattr(callback, "__self__", None)
        if (getattr(callback, "__func__", None) is file._delete_file_on_disk.__func__
                and owner.name == file.name and owner.file_url == file.file_url):
            queue.add(_blob_cleanup(frappe, file, digest))
            replaced += 1
        else:
            queue.add(callback)
    if replaced != 1:
        fail("Не подтверждён штатный обработчик удаления File")


def synchronize_runtime_media(document, record, contents):
    import frappe

    require_fleet_administrator()
    inventory = record["inventory_number"]
    if not re.fullmatch(r"[0-9]{3,}", inventory) or inventory != str(int(inventory)).zfill(3) or int(inventory) < 93:
        fail("Производные файлы доступны только для добавленного автомобиля")
    previous = document.get_doc_before_save()
    retired = {}
    old_plate = None
    old_photos = {}
    old_views = {}
    if previous:
        old_plate = _old_file(frappe, previous.get("registration_plate_file"),
                              previous.get("registration_plate_url"), "plate")
        for row in previous.photos:
            file = _old_file(frappe, row.get("public_file"), row.get("public_url"), "photo")
            if file:
                old_photos[row.name] = file
                old_views[row.view] = file
                retired[file.name] = file
        if old_plate:
            retired[old_plate.name] = old_plate
    publish = bool(document.publish_on_website)
    if publish and not len(record["photos"]) == len(contents) == len(document.photos) == 2:
        fail("Для публикации требуются два готовых ракурса")
    images = []
    plate = None
    if publish:
        prepared = [_prepare_png(record, photo, content) for photo, content
                    in zip(record["photos"], contents, strict=True)]
        images = [data for data, _ in prepared]
        if prepared[0][1] == prepared[1][1]:
            fail("Два ракурса совпадают")
        svg = build_registration_plate(record["registration_plate"]).encode()
        plate = _store(frappe, old_plate, svg, "plate")
    _save_fields(frappe, document, {"registration_plate_file": plate.name if plate else None,
                                    "registration_plate_url": plate.file_url if plate else None})
    rows = {row.view: row for row in document.photos}
    for index, photo in enumerate(record["photos"]):
        row = rows[photo["view"]]
        old = old_photos.get(row.name) or old_views.get(row.view)
        file = _store(frappe, old, images[index], "photo") if publish else None
        _save_fields(frappe, row, {"public_file": file.name if file else None,
                                   "public_url": file.file_url if file else None,
                                   "plate_url": plate.file_url if plate and photo["plate_corners"] else None})
    for file in retired.values():
        _remove_unused(frappe, file)
