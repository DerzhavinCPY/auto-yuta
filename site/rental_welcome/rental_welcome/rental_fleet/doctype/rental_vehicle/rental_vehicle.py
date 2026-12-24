"""Контроллер отдельного автомобиля автопарка."""

import frappe
from frappe.model.document import Document

from rental_welcome.rental_fleet.services.access import require_fleet_administrator
from rental_welcome.rental_fleet.services.documents import validate_vehicle_document
from rental_welcome.rental_fleet.services.runtime_validation import is_runtime_inventory


class RentalVehicle(Document):
    def insert(self, *args, **kwargs):
        if is_runtime_inventory(self.inventory_number):
            from rental_welcome.rental_fleet.services.runtime_transaction import runtime_vehicle_transaction
            with runtime_vehicle_transaction():
                return super().insert(*args, **kwargs)
        return super().insert(*args, **kwargs)

    def _save(self, *args, **kwargs):
        if is_runtime_inventory(self.inventory_number) and not self.is_new():
            from rental_welcome.rental_fleet.services.runtime_transaction import runtime_vehicle_transaction
            with runtime_vehicle_transaction():
                return super()._save(*args, **kwargs)
        return super()._save(*args, **kwargs)

    def autoname(self):
        require_fleet_administrator()
        self.name = self.inventory_number

    def validate(self):
        validate_vehicle_document(self)

    def on_update(self):
        if is_runtime_inventory(self.inventory_number):
            from rental_welcome.rental_fleet.services.runtime_documents import synchronize_runtime_document
            from rental_welcome.rental_fleet.services.validation import FleetValidationError
            try:
                synchronize_runtime_document(self)
            except FleetValidationError as exc:
                raise frappe.ValidationError(str(exc)) from exc

    def on_trash(self):
        if is_runtime_inventory(self.inventory_number) and self.publish_on_website:
            raise frappe.ValidationError("Сначала снимите автомобиль с публикации и сохраните запись, затем удалите её.")

    def before_rename(self, old, new, merge=False):
        raise frappe.ValidationError("Системный идентификатор автомобиля изменять нельзя")
