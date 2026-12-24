frappe.ui.form.on("Rental Vehicle", {
	refresh(frm) {
		if (frm.is_new()) return;

		frm.set_df_property("inventory_number", "read_only", 1);
		frm.toggle_display("inventory_number", true);

		const { name, public_slug, publish_on_website } = frm.doc;
		if (
			Number(publish_on_website) === 1 &&
			typeof public_slug === "string" &&
			/^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/.test(public_slug)
		) {
			frm.add_custom_button(__("Открыть публичную карточку"), () =>
				window.open("/cars/" + encodeURIComponent(public_slug), "_blank", "noopener")
			);
		}
		if (frappe.model.can_read("Rental Deal")) {
			frm.add_custom_button(__("Сделки по автомобилю"), () =>
				frappe.set_route("List", "Rental Deal", { vehicle: name })
			);
		}
	},
});
