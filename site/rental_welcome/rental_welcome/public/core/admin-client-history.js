frappe.provide("rental_welcome.admin");

(() => {
	function element(tag, text) {
		const node = document.createElement(tag);
		if (text != null) {
			node.textContent = text;
		}
		return node;
	}

	function formLink(doctype, name) {
		const link = element("a", name);
		link.href = frappe.utils.get_form_link(doctype, name);
		return link;
	}

	function renderTable(body, title, emptyMessage, columns, rows) {
		const heading = element("h5", title);
		body.append(heading);
		if (!rows.length) {
			body.append(element("p", emptyMessage));
			return;
		}

		const container = element("div");
		container.className = "table-responsive";
		const table = element("table");
		table.className = "table table-bordered";
		table.setAttribute("aria-label", title);

		const head = element("thead");
		const header = element("tr");
		for (const label of columns) {
			const cell = element("th", label);
			cell.scope = "col";
			header.append(cell);
		}
		head.append(header);

		const content = element("tbody");
		for (const row of rows) {
			const line = element("tr");
			for (const value of row) {
				const cell = element("td");
				if (typeof value === "string") {
					cell.textContent = value;
				} else {
					cell.append(value);
				}
				line.append(cell);
			}
			content.append(line);
		}

		table.append(head, content);
		container.append(table);
		body.append(container);
	}

	function showHistory(history) {
		const dialog = new frappe.ui.Dialog({
			title: __("История клиента"),
			size: "large",
			primary_action_label: __("Закрыть"),
			primary_action() {
				dialog.hide();
			},
		});

		renderTable(
			dialog.body,
			__("Обращения"),
			__("Обращений пока нет."),
			[__("Обращение"), __("Дата и время регистрации")],
			history.inquiries.map((row) => [
				formLink("Rental Inquiry", row.name),
				frappe.datetime.str_to_user(row.creation),
			])
		);
		renderTable(
			dialog.body,
			__("Сделки"),
			__("Сделок пока нет."),
			[__("Сделка"), __("Автомобиль"), __("Дата выдачи"), __("Ожидаемая дата возврата")],
			history.deals.map((row) => [
				formLink("Rental Deal", row.name),
				formLink("Rental Vehicle", row.vehicle),
				frappe.datetime.str_to_user(row.issue_date),
				frappe.datetime.str_to_user(row.expected_return_date),
			])
		);
		dialog.show();
	}

	rental_welcome.admin.show_client_history = function (client) {
		return frappe.call({
			method: "rental_welcome.rental_welcome.services.client_history.get_client_history",
			args: { client },
			freeze: true,
			freeze_message: __("Загрузка истории клиента…"),
			callback({ message }) {
				if (message) {
					showHistory(message);
				}
			},
		});
	};
})();
