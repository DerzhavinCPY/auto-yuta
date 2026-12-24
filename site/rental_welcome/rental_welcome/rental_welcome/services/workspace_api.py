from frappe.desk.doctype.custom_sidebar import custom_sidebar
from frappe.desk.doctype.custom_workspace import custom_workspace
from frappe.desk.doctype.sidebar import sidebar
from frappe.desk.doctype.workspace import workspace
from frappe.desk.page.workspace_restore import workspace_restore

from .admin_access import (
    WORKSPACE_NAME,
    can_access_admin,
    filter_navigation,
    require_workspace_access,
)
from .native_rpc import guard_rpc


def _check_name(arguments):
    require_workspace_access(arguments["name"])


def _check_workspace(arguments):
    require_workspace_access(arguments["workspace"])


def _without_admin_rows(field):
    def filter_rows(rows):
        if can_access_admin():
            return rows
        return [row for row in rows if row.get(field) != WORKSPACE_NAME]

    return filter_rows


get_manageable_workspaces = guard_rpc(
    workspace.get_manageable_workspaces, filter_result=_without_admin_rows("name")
)
get_workspace_settings = guard_rpc(workspace.get_workspace_settings, check=_check_name)
save_page = guard_rpc(workspace.save_page, check=_check_name)
update_page = guard_rpc(workspace.update_page, check=_check_name)
new_page = guard_rpc(workspace.new_page, filter_result=filter_navigation)
update_workspace_settings = guard_rpc(
    workspace.update_workspace_settings, check=_check_name, filter_result=filter_navigation
)
delete_page = guard_rpc(workspace.delete_page, check=_check_name, filter_result=filter_navigation)
set_workspace_module = guard_rpc(
    workspace.set_workspace_module, check=_check_name, filter_result=filter_navigation
)

reset_workspace_customization = guard_rpc(
    custom_workspace.reset_workspace_customization, check=_check_workspace
)
get_restorable_workspaces = guard_rpc(
    workspace_restore.get_restorable_workspaces, filter_result=_without_admin_rows("workspace")
)
restore_workspace_edits = guard_rpc(
    workspace_restore.restore_workspace_edits, check=_check_workspace, filter_result=filter_navigation
)

save_sidebar_customization = guard_rpc(
    custom_sidebar.save_sidebar_customization, filter_result=filter_navigation
)
save_site_sidebar = guard_rpc(custom_sidebar.save_site_sidebar, filter_result=filter_navigation)
reset_user_sidebar = guard_rpc(custom_sidebar.reset_user_sidebar, filter_result=filter_navigation)
reset_site_sidebar = guard_rpc(custom_sidebar.reset_site_sidebar, filter_result=filter_navigation)
reset_to_standard = guard_rpc(custom_sidebar.reset_to_standard, filter_result=filter_navigation)
save_app_sidebar = guard_rpc(sidebar.save_app_sidebar, filter_result=filter_navigation)
reset_app_sidebar = guard_rpc(sidebar.reset_app_sidebar, filter_result=filter_navigation)
