app_name = "rental_welcome"
app_title = "Auto-YUTA"
app_description = "Автопарк и сайт проката автомобилей Auto-YUTA"
app_publisher = ""
app_email = ""
app_license = "All rights reserved"
home_page = "index"
app_include_js = ["/assets/rental_welcome/core/admin-screen-export.js?v=3"]

website_route_rules = [
    {"from_route": "/cars/<public_slug>", "to_route": "car"},
]

doctype_js = {
    "Rental Client": ["public/core/admin-client-history.js", "public/core/admin-client.js"],
    "Rental Inquiry": ["public/core/admin-client-history.js", "public/core/admin-inquiry.js"],
    "Rental Vehicle": ["public/core/admin-vehicle.js", "public/rental_fleet/admin-vehicle.js"],
    "Rental Deal": "public/core/admin-deal.js",
    "Rental Booking Request": "public/core/admin-booking.js",
}

_admin_access = "rental_welcome.rental_welcome.services.admin_access"
_workspace_api = "rental_welcome.rental_welcome.services.workspace_api"
_data_output = "rental_welcome.rental_welcome.services.data_output"
_report_delivery = "rental_welcome.rental_welcome.services.report_delivery"
_fleet_file = "rental_welcome.rental_fleet.services.file_mixin"

before_request = f"{_fleet_file}.enforce_private_vehicle_upload"
auth_hooks = f"{_fleet_file}.require_private_vehicle_upload_administrator"

add_to_apps_screen = [
    {
        "name": app_name,
        "title": "Админка Auto-YUTA",
        "route": "/desk/админка-auto-yuta",
        "has_permission": f"{_admin_access}.can_access_admin",
    },
]

has_permission = {
    "Workspace": f"{_admin_access}.has_workspace_permission",
    "Custom Workspace": f"{_admin_access}.has_custom_workspace_permission",
    "Prepared Report": f"{_report_delivery}.has_report_output_permission",
    "Auto Email Report": f"{_report_delivery}.has_report_output_permission",
    "File": f"{_report_delivery}.has_cache_file_permission",
}
permission_query_conditions = {
    "Workspace": f"{_admin_access}.workspace_query_conditions",
    "Custom Workspace": f"{_admin_access}.custom_workspace_query_conditions",
    "Prepared Report": f"{_report_delivery}.prepared_report_query_conditions",
    "Auto Email Report": f"{_report_delivery}.auto_email_report_query_conditions",
    "File": f"{_report_delivery}.cache_file_query_conditions",
}

_workspace_write_events = {
    event: f"{_admin_access}.enforce_workspace_write"
    for event in ("before_validate", "before_rename", "on_trash")
}
_report_output_events = {
    event: f"{_report_delivery}.enforce_report_output_write"
    for event in ("before_validate", "on_trash")
}
extend_doctype_class = {
    "Prepared Report": f"{_report_delivery}.PreparedReportDelivery",
    "Auto Email Report": f"{_report_delivery}.AutoEmailReportDelivery",
    "File": [
        f"{_report_delivery}.PrivateReportCacheFile",
        f"{_fleet_file}.RentalVehicleFileMixin",
    ],
}
before_job = f"{_report_delivery}.check_prepared_job"

doc_events = {
    "Report": {
        event: f"{_report_delivery}.preserve_report_source"
        for event in ("before_validate", "before_rename", "on_trash")
    },
    "Prepared Report": _report_output_events,
    "Auto Email Report": _report_output_events,
    "File": {
        event: f"{_report_delivery}.enforce_cache_file_write"
        for event in ("before_validate", "on_trash")
    },
    "Workspace": _workspace_write_events,
    "Custom Workspace": _workspace_write_events,
    **{
        doctype: {"before_print": f"{_data_output}.check_document_print"}
        for doctype in (
            "Rental Vehicle", "Rental Vehicle Photo", "Rental Client", "Rental Inquiry", "Rental Deal",
            "Rental Booking Request",
        )
    },
}

_workspace_rpcs = {
    "frappe.desk.doctype.workspace.workspace": (
        "get_manageable_workspaces", "get_workspace_settings", "new_page", "save_page",
        "update_page", "update_workspace_settings", "delete_page", "set_workspace_module",
    ),
    "frappe.desk.doctype.custom_workspace.custom_workspace": ("reset_workspace_customization",),
    "frappe.desk.page.workspace_restore.workspace_restore": (
        "get_restorable_workspaces", "restore_workspace_edits",
    ),
    "frappe.desk.doctype.custom_sidebar.custom_sidebar": (
        "save_sidebar_customization",
        "save_site_sidebar", "reset_user_sidebar", "reset_site_sidebar", "reset_to_standard",
    ),
    "frappe.desk.doctype.sidebar.sidebar": (
        "save_app_sidebar", "reset_app_sidebar",
    ),
}
_prepared_report = "frappe.core.doctype.prepared_report.prepared_report"
_auto_email_report = "frappe.email.doctype.auto_email_report.auto_email_report"

override_whitelisted_methods = {
    **{
        f"{_prepared_report}.{method}": f"{_report_delivery}.{method}"
        for method in (
            "make_prepared_report", "get_reports_in_queued_state", "stop_prepared_report",
            "download_attachment", "enqueue_json_to_csv_conversion",
        )
    },
    f"{_auto_email_report}.download": f"{_report_delivery}.download_auto_email",
    f"{_auto_email_report}.send_now": f"{_report_delivery}.send_auto_email_now",
    "frappe.desk.desktop.get_desktop_page": f"{_admin_access}.get_desktop_page",
    **{
        f"{module}.{method}": f"{_workspace_api}.{method}"
        for module, methods in _workspace_rpcs.items()
        for method in methods
    },
    "frappe.desk.query_report.export_query": f"{_data_output}.export_query_report",
    "frappe.desk.reportview.export_query": f"{_data_output}.export_report_view",
    "frappe.core.doctype.data_export.exporter.export_data": f"{_data_output}.export_data",
    "frappe.core.doctype.data_import.data_import.download_template": f"{_data_output}.download_template",
    "frappe.utils.print_format.download_report_pdf": f"{_data_output}.download_report_pdf",
    "frappe.utils.print_format.download_pdf": f"{_data_output}.download_pdf",
    "frappe.utils.print_format.download_multi_pdf": f"{_data_output}.download_multi_pdf",
    "frappe.utils.print_format.download_multi_pdf_async": f"{_data_output}.download_multi_pdf_async",
    "frappe.utils.print_format_generator.render_builder_preview": f"{_data_output}.render_builder_preview",
    "frappe.utils.print_format_generator.download_builder_preview_pdf": f"{_data_output}.download_builder_preview_pdf",
    "frappe.utils.print_format_generator.download_pdf": f"{_data_output}.download_generator_pdf",
    "frappe.utils.weasyprint.download_pdf": f"{_data_output}.download_weasyprint_pdf",
    "frappe.www.printview.get_html_and_style": f"{_data_output}.get_html_and_style",
    "frappe.www.printview.get_rendered_raw_commands": f"{_data_output}.get_rendered_raw_commands",
    "frappe.utils.print_format.print_by_server": f"{_data_output}.print_by_server",
}
extend_bootinfo = f"{_admin_access}.hide_unauthorized_workspace"
