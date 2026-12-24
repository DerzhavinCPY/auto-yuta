from __future__ import annotations

import frappe
from frappe import _

WORKSPACE_NAME = "Админка Auto-YUTA"


def can_access_admin(user: str | None = None) -> bool:
    user = user or frappe.session.user
    return user == "Administrator" or (
        bool(user) and user != "Guest" and "System Manager" in frappe.get_roles(user)
    )


def require_admin_access() -> None:
    if not can_access_admin():
        raise frappe.PermissionError(_("Админка Auto-YUTA доступна администраторам."))


def is_admin_workspace(name: str) -> bool:
    # Resolve variants with the same database collation used by Workspace.
    return name == WORKSPACE_NAME or frappe.db.exists("Workspace", {"name": name}) == WORKSPACE_NAME


def _is_workspace_target(name) -> bool:
    return isinstance(name, str) and bool(name) and is_admin_workspace(name)


def require_workspace_access(*names) -> None:
    if not can_access_admin() and any(_is_workspace_target(name) for name in names):
        require_admin_access()


def has_workspace_permission(doc, ptype="read", user=None, debug=False):
    return doc.name != WORKSPACE_NAME or can_access_admin(user)


def has_custom_workspace_permission(doc, ptype="read", user=None, debug=False):
    return can_access_admin(user) or not any(
        _is_workspace_target(name) for name in (doc.name, doc.workspace)
    )


def workspace_query_conditions(user=None):
    if not can_access_admin(user):
        return frappe.qb.DocType("Workspace").name != WORKSPACE_NAME


def custom_workspace_query_conditions(user=None):
    if not can_access_admin(user):
        table = frappe.qb.DocType("Custom Workspace")
        return (table.workspace != WORKSPACE_NAME) & (table.name != WORKSPACE_NAME)


def enforce_workspace_write(doc, method=None, *args):
    if can_access_admin():
        return

    names = [doc.name]
    if doc.doctype == "Custom Workspace":
        names.append(doc.workspace)
        if previous := doc.get_doc_before_save():
            names.append(previous.workspace)
    if method == "before_rename":
        names.extend(args[:2])
    if any(_is_workspace_target(name) for name in names):
        require_admin_access()


@frappe.whitelist()
def get_desktop_page(page: str):
    from frappe.desk import desktop

    if not can_access_admin():
        page_data = frappe.parse_json(page)
        name = page_data.get("name") if isinstance(page_data, dict) else None
        if not isinstance(name, str) or not name:
            raise frappe.ValidationError(_("Укажите рабочую область."))
        require_workspace_access(name)
    return desktop.get_desktop_page(page)


def is_workspace_link(item) -> bool:
    return (
        (item.get("link_type") or item.get("type") or "").lower() == "workspace"
        and item.get("link_to") == WORKSPACE_NAME
    )


def _filter_sidebars(sidebars):
    public_sidebars = {}
    changed = False
    for name, sidebar in sidebars.items():
        workspaces = [page for page in sidebar["workspaces"] if page != WORKSPACE_NAME]
        items = [item for item in sidebar["items"] if not is_workspace_link(item)]
        if len(workspaces) == len(sidebar["workspaces"]) and len(items) == len(sidebar["items"]):
            public_sidebars[name] = sidebar
        else:
            changed = True
            if workspaces or items:
                public_sidebars[name] = {**sidebar, "workspaces": workspaces, "items": items}
    return public_sidebars, changed


def filter_navigation(payload):
    """Filter Auto-YUTA references after Desk boot and native navigation updates."""
    if not isinstance(payload, dict) or can_access_admin():
        return payload

    for key in ("workspaces", "workspace_pages"):
        if key in payload:
            workspaces = payload[key]
            payload[key] = {
                **workspaces,
                "pages": [page for page in workspaces["pages"] if page["name"] != WORKSPACE_NAME],
            }

    if "app_data" in payload:
        payload["app_data"] = [
            {**app, "dock": [item for item in app["dock"] if not is_workspace_link(item)]}
            for app in payload["app_data"]
        ]
    if "dock" in payload:
        payload["dock"] = {
            app: [item for item in items if not is_workspace_link(item)]
            for app, items in payload["dock"].items()
        }

    user = payload.get("user") or {}
    default_workspace = (user.get("default_workspace") or {}).get("name")
    protected_default = default_workspace == WORKSPACE_NAME
    if protected_default:
        payload["user"] = user.copy()
        payload["user"]["default_workspace"] = None
        default_workspace = None

    sidebars, changed = _filter_sidebars(payload.get("module_sidebars") or {})
    if changed:
        from frappe.boot import build_entity_module_map

        payload["module_sidebars"] = sidebars
        payload["entity_module"] = build_entity_module_map(sidebars)

    if "canonical_shell" in payload and (changed or protected_default):
        from frappe.desk.desk_views import DeskViews
        from frappe.desk.doctype.sidebar.sidebar import build_canonical_shells

        payload["canonical_shell"], payload["home_shell"] = build_canonical_shells(
            sidebars, payload.get("entity_module") or {}, DeskViews(),
            default_workspace=default_workspace,
        )

    return payload


def hide_unauthorized_workspace(bootinfo) -> None:
    filter_navigation(bootinfo)
