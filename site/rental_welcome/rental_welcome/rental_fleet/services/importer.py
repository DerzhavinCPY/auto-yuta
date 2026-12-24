"""Проверяемый транзакционный импорт закрытых карточек автопарка."""

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from .access import require_fleet_administrator
from .assets import inspect_png_bytes, validate_asset_files
from .publication import ASSET_PREFIX, record_from_document
from .validation import (CLASS_KEYS, FLEET_ROOT, PUBLIC_ROOT, FleetValidationError,
                         fail, load_approved, read_json, relative_path, text, validate_package)

DATA_ROOT = FLEET_ROOT / "data" / "vehicles"


class RollbackStorageUncertain(RuntimeError):
    """После сбоя записи состояние пути требует отдельной проверки."""

    code = "rollbackStorageUncertain"

    def __init__(self, file_url):
        self.file_url = file_url
        super().__init__(
            f"rollbackStorageUncertain (cleanup-required): {file_url}. "
            "После сбоя записи состояние и принадлежность пути не подтверждены. "
            "Автоматическое удаление не выполнено; требуется проверка администратором."
        )


def read_records(root):
    root = Path(root).resolve(strict=True)
    files = sorted(root.glob("*/*.json"))
    if not files:
        fail("Набор карточек пуст")
    if len(files) > 92:
        fail("Набор превышает согласованные 92 автомобиля")
    records = []
    for path in files:
        if not path.resolve(strict=True).is_relative_to(root):
            fail("JSON выходит за каталог набора")
        value = read_json(path)
        if not isinstance(value, dict):
            fail("Карточка должна быть объектом JSON")
        class_name = value.get("rental_class")
        if not isinstance(class_name, str) or path.parent.name != CLASS_KEYS.get(class_name) or path.stem != value.get("inventory_number"):
            fail("Путь JSON не соответствует автомобилю и классу")
        records.append(value)
    return records


def _existing_matches(frappe, record, contents):
    number = record["inventory_number"]
    if not frappe.db.exists("Rental Vehicle", number):
        return None
    existing = frappe.get_doc("Rental Vehicle", number)
    if record_from_document(existing) != record:
        fail(f"{number}: существующая карточка отличается; нужен явный проверенный набор изменений")
    rows = sorted(existing.as_dict()["photos"], key=lambda row: row["view"])
    for row, content in zip(rows, contents, strict=True):
        name = frappe.db.get_value("File", {"file_url": row["working_file"], "is_private": 1,
            "attached_to_doctype": "Rental Vehicle", "attached_to_name": number}, "name")
        if not name or hashlib.sha256(frappe.get_doc("File", name).get_content()).digest() != hashlib.sha256(content).digest():
            fail(f"{number}: существующее приватное вложение отличается")
    return existing


def _photo_rows(record, files):
    result = []
    for photo, file in zip(record["photos"], files, strict=True):
        result.append({
            "doctype": "Rental Vehicle Photo", "view": photo["view"], "caption": photo["caption"],
            "alt": photo["alt"], "working_file": file.file_url,
            "public_url": ASSET_PREFIX + photo["public_asset_path"], "source_width": photo["source_width"],
            "source_height": photo["source_height"], "plate_visible": int(photo["plate_visible"]),
            "plate_url": ASSET_PREFIX + photo["plate_asset_path"] if photo["plate_asset_path"] else None,
            "plate_corners": json.dumps(photo["plate_corners"]) if photo["plate_corners"] is not None else None,
        })
    return result


def import_fleet(dry_run: bool = True, publish: bool = False, source_root: str | None = None) -> dict:
    import frappe

    require_fleet_administrator()
    if type(dry_run) is not bool or type(publish) is not bool:
        raise frappe.ValidationError("dry_run и publish должны быть boolean")
    if source_root is not None and (not isinstance(source_root, str) or not source_root.strip()):
        raise frappe.ValidationError("Некорректный корень рабочих изображений")
    root = Path(source_root).resolve(strict=True) if source_root is not None else FLEET_ROOT.parents[3]
    try:
        records = validate_package(read_records(DATA_ROOT), approved=load_approved())
        prepared, seen_pixels = [], set()
        # Все JSON, ресурсы, исходники и конфликты проверяются до первой записи.
        for record in records:
            sources, hashes = validate_asset_files(record, public_root=PUBLIC_ROOT, source_root=root,
                                                   require_registration=publish)
            if seen_pixels.intersection(hashes):
                fail("Изображение повторно используется в другой карточке")
            seen_pixels.update(hashes)
            contents = [path.read_bytes() for path in sources]
            if any(inspect_png_bytes(content)["pixel_sha256"] != expected
                   for content, expected in zip(contents, hashes, strict=True)):
                fail("Рабочие файлы изменились во время проверки")
            existing = _existing_matches(frappe, record, contents)
            for key in ("public_slug", "registration_plate", "inventory_number"):
                other = frappe.db.get_value("Rental Vehicle", {key: record[key]}, "name")
                if other and other != record["inventory_number"]:
                    fail(f"Значение {key} уже используется другой карточкой")
            prepared.append((record, contents, existing))
    except FleetValidationError as exc:
        raise frappe.ValidationError(str(exc)) from exc
    result = {"dry_run": dry_run, "publish": publish, "validated": len(records),
              "created": [], "unchanged": [], "published": []}
    if dry_run:
        result["would_create"] = [r["inventory_number"] for r, _, old in prepared if old is None]
        result["unchanged"] = [r["inventory_number"] for r, _, old in prepared if old is not None]
        return result
    point = "fleet_import_" + uuid4().hex
    file_attempts = []
    frappe.db.savepoint(point)
    try:
        for record, contents, existing in prepared:
            number = record["inventory_number"]
            if existing is not None:
                if publish and not existing.publish_on_website:
                    existing.publish_on_website = 1
                    existing.save()
                    result["published"].append(number)
                else:
                    result["unchanged"].append(number)
                continue
            files = []
            for photo, content in zip(record["photos"], contents, strict=True):
                file = frappe.get_doc({"doctype": "File", "file_name": Path(photo["working_source_path"]).name,
                                       "is_private": 1, "content": content})
                # Сохраняем и прерванный insert; факт создания проверяется по
                # состоянию File после отката, а не по наличию имени или URL.
                file_attempts.append(file)
                file.insert()
                text(file.file_url, "working_file")
                if not file.file_url.startswith("/private/files/"):
                    fail("Хранилище не создало приватный рабочий URL")
                relative_path(file.file_url[len("/private/"):], "working_file")
                files.append(file)
            fields = {key: value for key, value in record.items() if key != "photos"}
            document = frappe.get_doc(dict(fields, doctype="Rental Vehicle", name=number,
                publish_on_website=int(publish), photos=_photo_rows(record, files)))
            document.insert()
            for file in files:
                file.attached_to_doctype = "Rental Vehicle"
                file.attached_to_name = number
                file.save()
            result["created"].append(number)
            if publish:
                result["published"].append(number)
    except Exception as original:
        frappe.db.rollback(save_point=point)
        cleanup_errors = []
        # Savepoint не запускает rollback watchers Frappe. В pinned File новый
        # не-overwrite blob получает new_file после save_file, а original_content
        # удаляется перед его записью. Ранний отказ и reuse сохраняют исходное
        # содержимое во flags: их restore hooks здесь вызывать нельзя.
        for file in reversed(file_attempts):
            if not file.flags.get("new_file"):
                # URL назначается до write/fsync, а new_file — после их успеха.
                # Такой путь нельзя считать ни чистым, ни доказанно созданным нами.
                if file.file_url and "original_content" not in file.flags:
                    cleanup_errors.append(RollbackStorageUncertain(file.file_url))
                continue
            if "original_content" in file.flags:
                continue
            try:
                file.on_rollback()
            except Exception as exc:
                cleanup_errors.append(exc)
        if cleanup_errors:
            raise ExceptionGroup("Импорт отменён; требуется проверка хранилища", [original, *cleanup_errors])
        raise
    finally:
        frappe.db.release_savepoint(point)
    # Commit принадлежит интегратору/штатному жизненному циклу запроса Frappe.
    return result
