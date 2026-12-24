frappe.ui.form.on("Rental Client", {
	refresh(frm) {
		if (frm.is_new()) return;

		frm.add_custom_button(__("История клиента"), () =>
			rental_welcome.admin.show_client_history(frm.doc.name)
		);
		if (frappe.model.can_create("Rental Inquiry")) {
			frm.add_custom_button(__("Зафиксировать обращение"), () =>
				frappe.new_doc("Rental Inquiry", { client: frm.doc.name })
			);
		}
		if (frappe.model.can_create("Rental Deal")) {
			frm.add_custom_button(__("Новая сделка"), () =>
				frappe.new_doc("Rental Deal", { client: frm.doc.name, inquiry: "" })
			);
		}
		if (frappe.model.can_read("Rental Booking Request")) {
			const choose_booking = async (cancel) => {
				const method = "rental_welcome.rental_welcome.services.booking_admin.";
				const response = await frappe.call({
					method: method + "get_client_bookings", args: { client: frm.doc.name },
				});
				const bookings = (response.message?.bookings || []).filter((row) =>
					!cancel || ["Новая", "Подтверждена"].includes(row.status)
				);
				if (!bookings.length) {
					frappe.msgprint(__(cancel ? "Активных броней не найдено." : "Броней не найдено."));
					return;
				}
				frappe.prompt([{
					fieldname: "booking", fieldtype: "Select", label: __("Выберите бронь"), reqd: 1,
					options: bookings.map((row) => ({
						value: row.name,
						label: [row.customer_name, row.vehicle, row.issue_date, row.expected_return_date, row.status].join(" · "),
					})),
				}], ({ booking }) => {
					if (!cancel) {
						frappe.set_route("Form", "Rental Booking Request", booking);
						return;
					}
					frappe.confirm(__("Отменить выбранную бронь? Запись останется в истории."), async () => {
						await frappe.call({
							method: method + "cancel_client_booking",
							args: { client: frm.doc.name, booking },
						});
						frappe.show_alert({ message: __("Бронь отменена"), indicator: "green" });
					});
				}, __(cancel ? "Отмена брони клиента" : "Брони клиента"), __("Выбрать"));
			};
			frm.add_custom_button(__("Брони клиента"), () => choose_booking(false));
			if (frappe.model.can_write("Rental Booking Request")) {
				frm.add_custom_button(__("Отменить бронь"), () => choose_booking(true));
			}
		}
	},
});
