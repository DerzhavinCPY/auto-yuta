"""Приватность рабочих вложений Rental Vehicle в Frappe."""

from urllib.parse import unquote

from .access import require_fleet_administrator

_VEHICLE = "Rental Vehicle"
_UPLOAD_METHODS = ("upload_file", "frappe.handler.upload_file")
_UPLOAD_PATHS = frozenset(
    f"{prefix}/method/{method}"
    for prefix in ("/api", "/api/v1", "/api/v2")
    for method in _UPLOAD_METHODS
)
_PRIVATE_FILES = "/private/files/"


def _is_vehicle_upload(request, form):
    if request.method != "POST" or form.get("doctype") != _VEHICLE:
        return False

    command = form.get("cmd")
    if command:
        return command in _UPLOAD_METHODS
    return request.path.rstrip("/") in _UPLOAD_PATHS


def require_private_vehicle_upload_administrator():
    """Проверить пользователя после аутентификации, до запуска upload_file."""
    import frappe

    if _is_vehicle_upload(frappe.request, frappe.form_dict):
        require_fleet_administrator()


def enforce_private_vehicle_upload():
    """Установить приватность до открытия временного файла в upload_file."""
    import frappe

    form = frappe.form_dict
    if not _is_vehicle_upload(frappe.request, form):
        return

    # Библиотека может переопределить is_private внутри upload_file.
    if form.get("library_file_name") or form.get("file_url"):
        raise frappe.ValidationError("Загрузите рабочую фотографию с устройства")
    form["is_private"] = 1
    form.pop("optimize", None)


class RentalVehicleFileMixin:
    def before_insert(self):
        if self.attached_to_doctype == _VEHICLE:
            self.is_private = 1
            self._validate_vehicle_file()
        return super().before_insert()

    def validate(self):
        import frappe

        previous = self.get_doc_before_save()
        if previous and previous.attached_to_doctype == _VEHICLE:
            if (
                self.attached_to_doctype != _VEHICLE
                or self.attached_to_name != previous.attached_to_name
            ):
                raise frappe.ValidationError("Рабочий файл должен оставаться вложением своего автомобиля")

        if (
            previous
            and str(self.is_private) != str(previous.is_private)
            and self.content_hash
            and frappe.db.exists("File", {
                "attached_to_doctype": _VEHICLE,
                "content_hash": self.content_hash,
            })
        ):
            # Frappe обновляет приватность всех записей с этим хешем.
            raise frappe.ValidationError("Приватность рабочих файлов автопарка менять нельзя")

        if self.attached_to_doctype == _VEHICLE:
            self._validate_vehicle_file()
        return super().validate()

    def make_thumbnail(self, *args, **kwargs):
        if self.attached_to_doctype == _VEHICLE:
            import frappe

            # Штатный File.make_thumbnail сохраняет результат в public.
            raise frappe.ValidationError("Публичная миниатюра рабочего файла запрещена")
        return super().make_thumbnail(*args, **kwargs)

    def _validate_vehicle_file(self):
        import frappe

        require_fleet_administrator()
        if not self.attached_to_name or self.is_folder or str(self.is_private) != "1":
            raise frappe.ValidationError("Рабочий файл должен быть приватным вложением автомобиля")
        if self.file_url:
            url = unquote(self.file_url)
            filename = url.removeprefix(_PRIVATE_FILES)
            if (
                not url.startswith(_PRIVATE_FILES)
                or filename in ("", ".", "..")
                or any(char in filename for char in "/\\?#\0")
            ):
                raise frappe.ValidationError("Рабочий файл должен находиться в приватном хранилище")
