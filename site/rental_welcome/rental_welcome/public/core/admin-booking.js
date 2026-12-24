frappe.ui.form.on("Rental Booking Request", {
	refresh(frm) {
		if (frm.is_new()) return;
		const change_status = (status) => {
			if (frm.is_dirty()) {
				frappe.msgprint(__("Сначала сохраните изменения формы."));
				return;
			}
			frappe.confirm(__("Подтвердить изменение статуса брони?"), async () => {
				await frm.set_value("status", status);
				await frm.save();
			});
		};
		if (["Новая", "Подтверждена"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Отменить бронь"), () => change_status("Отменена"));
			frm.add_custom_button(__("Отказать в бронировании"), () => change_status("Отказ"));
		}
		if (frm.doc.status === "Новая") {
			frm.add_custom_button(__("Подтвердить бронь"), () => change_status("Подтверждена"));
		}
		if (frm.doc.status === "Подтверждена") {
			frm.add_custom_button(__("Автомобиль выдан"), () => change_status("Выдана"));
		}
		frm.add_custom_button(__("Найти клиента"), () =>
			frappe.set_route("List", "Rental Client", { phone: frm.doc.phone })
		);
		if (!frm.doc.client && frappe.model.can_create("Rental Client")) {
			frm.add_custom_button(__("Зарегистрировать клиента"), () =>
				frappe.new_doc("Rental Client", { first_name: frm.doc.customer_name, phone: frm.doc.phone })
			);
		}
		if (frm.doc.client && frappe.model.can_create("Rental Inquiry")) {
			frm.add_custom_button(__("Зафиксировать обращение"), () =>
				frappe.new_doc("Rental Inquiry", { client: frm.doc.client })
			);
		}
		if (frm.doc.client && frm.doc.inquiry && frappe.model.can_create("Rental Deal")) {
			frm.add_custom_button(__("Новая сделка"), () =>
				frappe.new_doc("Rental Deal", {
					client: frm.doc.client, inquiry: frm.doc.inquiry, vehicle: frm.doc.vehicle,
					issue_date: frm.doc.issue_date, expected_return_date: frm.doc.expected_return_date,
				})
			);
		}
	},
});
