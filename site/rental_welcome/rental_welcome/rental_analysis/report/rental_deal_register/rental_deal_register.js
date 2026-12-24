(() => {
    const reportNames = ["Rental Fleet Values", "Rental Deal Register"];

    function formatMoney(value) {
        if (value === "-0.00") value = "0.00";
        const parts = typeof value === "string" && /^(0|[1-9][0-9]*)\.([0-9]{2})$/.exec(value);
        if (!parts) return "—";

        const format = get_number_format("RUB");
        const info = get_number_format_info(format);
        let whole = parts[1];
        if (parts[2] >= "50") whole = (BigInt(whole) + 1n).toString();
        if (info.group_sep) {
            if (format === "#,##,###.##" && whole.length > 3) {
                whole = whole.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, info.group_sep)
                    + info.group_sep + whole.slice(-3);
            } else {
                whole = whole.replace(/\B(?=(\d{3})+(?!\d))/g, info.group_sep);
            }
        }
        const zero = format_number(0, format, 0);
        return format_currency(0, "RUB", 0).replace(zero, () => whole);
    }

    function prepareSummary(report) {
        if (report._rental_money_summary || typeof report.render_summary !== "function") return;
        const original = report.render_summary;
        report.render_summary = function (items, ...args) {
            if (!reportNames.includes(this.report_name) || !Array.isArray(items)) {
                return original.call(this, items, ...args);
            }
            const display = items.map(item => item.datatype === "Currency" && item.currency === "RUB"
                ? {...item, datatype: "Data", value: formatMoney(item.value)}
                : item);
            return original.call(this, display, ...args);
        };
        report._rental_money_summary = true;
    }

    frappe.query_reports["Rental Deal Register"] = {
        filters: [
            { fieldname: "client", label: __("Клиент"), fieldtype: "Link", options: "Rental Client" },
            { fieldname: "vehicle", label: __("Автомобиль"), fieldtype: "Link", options: "Rental Vehicle" },
            { fieldname: "issue_date_from", label: __("Дата выдачи с"), fieldtype: "Date" },
            { fieldname: "issue_date_to", label: __("Дата выдачи по"), fieldtype: "Date" },
            { fieldname: "expected_return_date_from", label: __("Ожидаемый возврат с"), fieldtype: "Date" },
            { fieldname: "expected_return_date_to", label: __("Ожидаемый возврат по"), fieldtype: "Date" }
        ],
        onload: prepareSummary,
        formatter(value, row, column, data, default_formatter) {
            if (column.fieldtype === "Currency") return formatMoney(value);
            return default_formatter(value, row, column, data);
        }
    };
})();
