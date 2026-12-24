frappe.ui.form.on("Rental Deal", {
	setup(frm) {
		frm.set_query("inquiry", () => ({ filters: { client: frm.doc.client || "" } }));
	},
	refresh(frm) {
		if (frm.is_new()) return;

		const links = [
			[__("Открыть клиента"), "Rental Client", frm.doc.client],
			[__("Открыть обращение"), "Rental Inquiry", frm.doc.inquiry],
			[__("Открыть автомобиль"), "Rental Vehicle", frm.doc.vehicle],
		];
		for (const [label, doctype, name] of links) {
			if (name && frappe.model.can_read(doctype)) {
				frm.add_custom_button(label, () => frappe.set_route("Form", doctype, name));
			}
		}
	},
});
