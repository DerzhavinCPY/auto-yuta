(function (root, factory) {
    const api = factory(root);
    if (typeof module === "object" && module.exports) {
        module.exports = api;
    } else {
        root.frappe.provide("rental_welcome.admin");
        root.rental_welcome.admin.screen_export = api;
        api.installLifecycle();
    }
})(typeof window === "undefined" ? globalThis : window, function (root) {
    "use strict";

    const ENDPOINT = "/api/method/rental_welcome.rental_welcome.services.screen_export.download";
    const LABEL = "Скачать Excel";
    const LISTS = new Set(["Rental Vehicle", "Rental Client", "Rental Inquiry", "Rental Deal", "Rental Booking Request"]);
    const REPORTS = {
        "Rental Deal Register": {
            key: "deal",
            fields: new Set(["deal", "client", "inquiry", "vehicle", "issue_date", "expected_return_date", "daily_rate_snapshot", "rental_days", "planned_amount"]),
        },
        "Rental Fleet Values": {
            key: "vehicle", fields: new Set(["vehicle", "brand", "model", "rental_class", "asset_value", "daily_rate"]),
        },
    };
    const PRIVATE_FIELDS = new Set(["token_hash", "confirmation_email_queue"]);
    const buttons = new WeakMap();
    const busy = new WeakSet();
    let installed = false;

    function requireState(condition, message) {
        if (!condition) throw new Error(message);
    }

    function plainField(name, definition = {}) {
        requireState(typeof name === "string" && /^[a-zA-Z_][a-zA-Z0-9_]*$/.test(name),
            "Выгрузка связанных, дочерних и вычисляемых столбцов пока не поддерживается. Оставьте обычные поля текущего раздела.");
        requireState(!PRIVATE_FIELDS.has(name) && !definition.hidden && definition.fieldtype !== "Password",
            "Скрытые и служебные поля не входят в выгрузку текущей таблицы.");
        requireState(!name.startsWith("custom_") && !definition.is_custom_field && definition.doctype !== "Custom Field" && !definition.is_virtual,
            "Выгрузка добавленных и вычисляемых столбцов пока не поддерживается. Оставьте обычные поля текущего раздела.");
        return name;
    }

    function unique(values, message) {
        requireState(new Set(values).size === values.length, message);
        return values;
    }

    function jsonCopy(value) {
        return JSON.parse(JSON.stringify(value));
    }

    function rowNames(data, indexes, key) {
        requireState(Array.isArray(data) && Array.isArray(indexes), "Таблица ещё загружается. Дождитесь загрузки и повторите выгрузку.");
        return unique(indexes.map((index) => {
            requireState(Number.isInteger(index) && index >= 0 && index < data.length,
                "Состояние таблицы изменилось. Обновите её и повторите выгрузку.");
            const name = data[index]?.[key];
            requireState(typeof name === "string" && name.length > 0 && name.length <= 140 && !/[\x00-\x1f]/.test(name),
                "Не удалось определить строки таблицы. Обновите её и повторите выгрузку.");
            return name;
        }), "В таблице есть повторяющиеся или дочерние строки. Для выгрузки используйте плоский список без группировки.");
    }

    function tableIndexes(table) {
        const visible = table?.bodyRenderer?.visibleRowIndices;
        const order = table?.datamanager?.rowViewOrder;
        requireState(Array.isArray(visible) && Array.isArray(order),
            "Таблица ещё загружается. Дождитесь загрузки и повторите выгрузку.");
        const included = new Set(visible);
        return order.filter((index) => included.has(index));
    }

    function selectedFields(fields) {
        requireState(fields.length > 0, "В таблице нет видимых столбцов. Добавьте столбец и повторите выгрузку.");
        return unique(fields, "Выгрузка повторяющихся столбцов пока не поддерживается. Уберите повтор столбца.");
    }

    function reportPayload(report) {
        const spec = Object.hasOwn(REPORTS, report?.report_name) ? REPORTS[report.report_name] : null;
        requireState(spec, "Выгрузка доступна только для финансовых отчётов Auto-YUTA.");
        requireState(!report.raw_data?.add_total_row,
            "Выгрузка дополнительной итоговой строки пока не поддерживается. Отключите её и повторите выгрузку.");
        requireState(typeof report.get_visible_columns === "function" && Array.isArray(report.data),
            "Отчёт ещё загружается. Дождитесь загрузки и повторите выгрузку.");
        const visible = report.datatable?.bodyRenderer?.visibleRowIndices;
        requireState(Array.isArray(visible), "Отчёт ещё загружается. Дождитесь загрузки и повторите выгрузку.");
        const fields = selectedFields(report.get_visible_columns().map((column) => {
            const field = plainField(column.fieldname, column);
            requireState(spec.fields.has(field), "Выгрузка добавленных и связанных столбцов пока не поддерживается. Уберите их из текущего отчёта.");
            return field;
        }));
        const indexes = visible.length === 0 ? []
            : typeof report.get_validated_visible_indexes === "function"
                ? report.get_validated_visible_indexes() : tableIndexes(report.datatable);
        const filters = report.get_filter_values(true);
        requireState(filters && typeof filters === "object" && !Array.isArray(filters), "Не удалось прочитать фильтры отчёта. Обновите отчёт.");
        return {view: "report", name: report.report_name, filters: jsonCopy(filters), fields,
            row_names: rowNames(report.data, indexes, spec.key)};
    }

    function listPayload(view) {
        requireState(LISTS.has(view?.doctype), "Выгрузка доступна только для учётных разделов Auto-YUTA.");
        const args = typeof view.get_args === "function" ? view.get_args() : {};
        requireState(!view.group_by && !args.group_by && !args.aggregate_function,
            "Выгрузка с группировкой пока не поддерживается. Отключите группировку и повторите выгрузку.");
        requireState(!view.add_totals_row,
            "Выгрузка дополнительной итоговой строки пока не поддерживается. Отключите итоги и повторите выгрузку.");
        requireState(!view.get_unique_cdt_in_view?.().length,
            "Выгрузка дочерних и связанных строк пока не поддерживается. Уберите связанные столбцы.");
        requireState(Array.isArray(view.data), "Список ещё загружается. Дождитесь загрузки и повторите выгрузку.");
        let fields, indexes;
        if (view.datatable) {
            fields = view.datatable.datamanager.getColumns(true).map((column) => {
                const definition = column.docfield || {};
                requireState(!definition.parent || definition.parent === view.doctype,
                    "Выгрузка дочерних и связанных столбцов пока не поддерживается. Оставьте поля текущего раздела.");
                return plainField(column.id, definition);
            });
            indexes = tableIndexes(view.datatable);
        } else {
            requireState(Array.isArray(view.columns), "Не удалось прочитать столбцы списка. Обновите список.");
            fields = view.columns.flatMap((column) => {
                if (column.type === "Tag") return view.tags_shown ? ["_user_tags"] : [];
                if (column.type === "Status") {
                    requireState(view.meta?.fields?.some((field) => field.fieldname === "status"),
                        "Выгрузка вычисляемого статуса пока не поддерживается. Используйте обычное поле статуса.");
                    return ["status"];
                }
                requireState(["Subject", "Field"].includes(column.type), "Тип столбца не поддерживается для выгрузки. Используйте обычные поля списка.");
                const definition = column.df || {};
                requireState(!definition.parent || definition.parent === view.doctype,
                    "Выгрузка дочерних и связанных столбцов пока не поддерживается. Оставьте поля текущего раздела.");
                return [plainField(definition.fieldname, definition)];
            });
            indexes = view.data.map((_, index) => index);
        }
        const filters = view.get_filters_for_args();
        requireState(Array.isArray(filters), "Не удалось прочитать фильтры списка. Обновите список.");
        const payload = {view: "list", name: view.doctype, filters: jsonCopy(filters),
            fields: selectedFields(fields), row_names: rowNames(view.data, indexes, "name")};
        if (args.or_filters != null) {
            requireState(Array.isArray(args.or_filters), "Не удалось прочитать условия поиска. Обновите список.");
            payload.or_filters = jsonCopy(args.or_filters);
        }
        return payload;
    }

    function downloadFilename(header) {
        let candidate = "";
        if (typeof header === "string") {
            const extended = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(header);
            const ordinary = /filename\s*=\s*(?:"([^"]*)"|([^;]*))/i.exec(header);
            try {
                candidate = extended ? decodeURIComponent(extended[1].trim()) : (ordinary?.[1] || ordinary?.[2] || "").trim();
            } catch (_) {
                candidate = "";
            }
        }
        return /^Auto-YUTA_[^\\/\x00-\x1f<>:"|?*]{1,160}\.xlsx$/i.test(candidate)
            ? candidate : `Auto-YUTA_${new Date().toISOString().slice(0, 10)}.xlsx`;
    }

    async function responseError(response) {
        let message = response.status === 401 || response.status === 403
            ? "Недостаточно прав для выгрузки. Проверьте вход в админку."
            : "Не удалось скачать Excel. Обновите таблицу и повторите попытку.";
        try {
            const details = await response.json();
            if (details._server_messages) {
                const messages = JSON.parse(details._server_messages);
                const first = typeof messages[0] === "string" ? JSON.parse(messages[0]) : messages[0];
                if (typeof first?.message === "string") message = first.message;
            } else if (typeof details.message === "string") {
                message = details.message;
            }
        } catch (_) { /* Ответ без JSON использует общее сообщение. */ }
        return new Error(message);
    }

    async function download(payload, env = root) {
        requireState(typeof env.frappe?.csrf_token === "string" && env.frappe.csrf_token.length > 0,
            "Сеанс админки истёк. Обновите страницу и повторите выгрузку.");
        let response;
        try {
            response = await env.fetch(ENDPOINT, {
                method: "POST", credentials: "same-origin",
                headers: {"X-Frappe-CSRF-Token": env.frappe.csrf_token, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
                body: new URLSearchParams({payload: JSON.stringify(payload)}).toString(),
            });
        } catch (_) {
            throw new Error("Не удалось связаться с сайтом. Проверьте подключение и повторите выгрузку.");
        }
        if (!response.ok) throw await responseError(response);
        const contentType = response.headers.get("Content-Type") || "";
        requireState(/application\/(?:vnd\.openxmlformats-officedocument\.spreadsheetml\.sheet|octet-stream)/i.test(contentType),
            "Сайт не вернул файл Excel. Обновите страницу и повторите выгрузку.");
        const blob = await response.blob();
        requireState(blob.size > 0, "Сайт вернул пустой файл. Повторите выгрузку.");
        const url = env.URL.createObjectURL(blob);
        const anchor = env.document.createElement("a");
        anchor.href = url;
        anchor.download = downloadFilename(response.headers.get("Content-Disposition"));
        anchor.style.display = "none";
        try {
            env.document.body.append(anchor);
            anchor.click();
        } finally {
            anchor.remove();
            env.setTimeout(() => env.URL.revokeObjectURL(url), 1000);
        }
    }

    function currentContext(env) {
        const frappe = env.frappe;
        const route = frappe?.get_route?.() || [];
        const routeType = String(route[0] || "").toLowerCase();
        if (routeType === "query-report" && Object.hasOwn(REPORTS, route[1])) {
            const report = frappe.query_report;
            return report?.report_name === route[1] ? {page: report.page, payload: () => reportPayload(report)} : null;
        }
        if (routeType === "list" && LISTS.has(route[1])) {
            const kind = String(route[2] || "List").toLowerCase();
            const current = env.cur_list;
            const view = current?.doctype === route[1] && String(current.view_name).toLowerCase() === kind
                ? current : frappe.get_list_view?.(route[1]);
            if (view?.doctype === route[1] && String(view.view_name).toLowerCase() === kind && ["list", "report"].includes(kind)) {
                return {page: view.page, payload: () => listPayload(view)};
            }
        }
        return null;
    }

    function escapeHtml(text) {
        return String(text).replace(/[&<>"']/g, (char) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[char]));
    }

    function attachButton(env = root) {
        const frappe = env.frappe;
        if (!(frappe?.session?.user === "Administrator" || frappe?.user?.has_role?.("System Manager"))) return;
        const context = currentContext(env);
        const page = context?.page;
        if (!page?.add_inner_button) return;
        const prior = buttons.get(page);
        const menuItem = page.menu?.find?.(`[data-label="${encodeURIComponent(LABEL)}"]`);
        if (prior?.isConnected && (!menuItem || menuItem.length)) return;
        const button = page.add_inner_button(LABEL, async () => {
            if (busy.has(page)) return;
            busy.add(page);
            const element = buttons.get(page);
            if (element) element.disabled = true;
            try {
                const current = currentContext(env);
                requireState(current?.page === page, "Откройте нужную таблицу и повторите выгрузку.");
                await download(current.payload(), env);
            } catch (error) {
                frappe.msgprint({title: "Выгрузка Excel", message: escapeHtml(error.message), indicator: "red"});
            } finally {
                busy.delete(page);
                if (element) element.disabled = false;
            }
        });
        const element = button?.[0] || button;
        if (element && (typeof element === "object" || typeof element === "function")) {
            element.setAttribute?.("title", "В файл попадут строки, загруженные в текущую таблицу, и её видимые столбцы.");
            buttons.set(page, element);
        }
    }

    function installLifecycle(env = root) {
        if (installed || !env.document || !env.frappe) return;
        installed = true;
        let scheduled = false;
        const schedule = () => {
            if (scheduled) return;
            scheduled = true;
            const run = () => { scheduled = false; attachButton(env); };
            if (env.requestAnimationFrame) env.requestAnimationFrame(run);
            else Promise.resolve().then(run);
        };
        env.frappe.router?.on?.("change", schedule);
        if (env.jQuery) env.jQuery(env.document).on("ajaxComplete.autoYutaScreenExport page-change.autoYutaScreenExport", schedule);
        const observe = () => {
            if (env.MutationObserver && env.document.body) {
                const observer = new env.MutationObserver(schedule);
                observer.observe(env.document.querySelector("#container") || env.document.body, {childList: true, subtree: true});
            }
            schedule();
        };
        if (env.document.readyState === "loading") env.document.addEventListener("DOMContentLoaded", observe, {once: true});
        else observe();
    }

    return {reportPayload, listPayload, downloadFilename, download, attachButton, installLifecycle};
});
