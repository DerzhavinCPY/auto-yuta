"""Серверная граница административных операций автопарка."""


def require_fleet_administrator():
    import frappe

    user = frappe.session.user
    if user == "Guest" or (user != "Administrator" and "System Manager" not in frappe.get_roles(user)):
        raise frappe.PermissionError("Операция автопарка доступна только администратору")
