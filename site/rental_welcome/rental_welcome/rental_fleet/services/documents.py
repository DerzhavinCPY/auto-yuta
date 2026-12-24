"""Проверки административного документа перед сохранением."""

from .access import require_fleet_administrator
from .assets import inspect_png, validate_asset_files, validate_working_image
from .publication import _check, _mapping, record_from_document
from .validation import PUBLIC_ROOT, FleetValidationError, confined_path, database_money, fail


def validate_vehicle_document(document):
    import frappe

    require_fleet_administrator()
    try:
        values = {key: database_money(_mapping(document).get(key), key)
                  for key in ("daily_rate", "asset_value")}
        for key, value in values.items():
            if isinstance(document, dict):
                document[key] = value
            else:
                setattr(document, key, value)
        doc = _mapping(document)
        from .runtime_validation import is_runtime_inventory
        if is_runtime_inventory(doc.get("inventory_number")):
            from .runtime_documents import validate_runtime_document
            return validate_runtime_document(document)
        r = record_from_document(doc)
        published = _check(doc.get("publish_on_website", 0), "publish_on_website")
        for key in ("inventory_number", "registration_plate", "public_slug"):
            name = frappe.db.get_value("Rental Vehicle", {key: r[key]}, "name")
            if name and name != r["inventory_number"]:
                fail(f"Значение {key} используется другой карточкой")
        working_hashes = set()
        checked_photos = {photo["view"]: photo for photo in r["photos"]}
        for photo in doc["photos"]:
            row = _mapping(photo)
            name = frappe.db.get_value("File", {"file_url": row["working_file"], "is_private": 1}, "name")
            if not name:
                fail("Рабочее изображение не является приватным File")
            attachment = frappe.get_doc("File", name)
            if bool(attachment.attached_to_doctype) != bool(attachment.attached_to_name):
                fail("Неполная привязка рабочего изображения")
            if attachment.attached_to_doctype and (attachment.attached_to_doctype != "Rental Vehicle" or attachment.attached_to_name != r["inventory_number"]):
                fail("Рабочее изображение относится к другой записи")
            checked_photo = checked_photos[row["view"]]
            info = validate_working_image(r, checked_photo, attachment.get_content())
            if info["pixel_sha256"] in working_hashes:
                fail("Два ракурса используют одно рабочее изображение")
            working_hashes.add(info["pixel_sha256"])
            if published:
                public = inspect_png(confined_path(PUBLIC_ROOT, checked_photo["public_asset_path"]), public=True)
                if any(info[key] != public[key] for key in ("width", "height", "pixel_sha256", "alpha_sha256")):
                    fail("Приватный File не соответствует публичному снимку этого ракурса")
        if published:
            validate_asset_files(r, public_root=PUBLIC_ROOT, require_registration=True)
        return r
    except FleetValidationError as exc:
        raise frappe.ValidationError(str(exc)) from exc
