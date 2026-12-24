frappe.ui.form.on("Rental Inquiry", {
	refresh(frm) {
		if (frm.is_new()) return;

		const { client, name: inquiry } = frm.doc;
		if (client) {
			frm.add_custom_button(__("История клиента"), () =>
				rental_welcome.admin.show_client_history(client)
			);
			if (frappe.model.can_create("Rental Deal")) {
				frm.add_custom_button(__("Новая сделка"), () =>
					frappe.new_doc("Rental Deal", { client, inquiry })
				);
			}
		}
		if (frappe.model.can_read("Rental Deal")) {
			frm.add_custom_button(__("Сделки по обращению"), () =>
				frappe.set_route("List", "Rental Deal", { inquiry })
			);
		}
	},
});
