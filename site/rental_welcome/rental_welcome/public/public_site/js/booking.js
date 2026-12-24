(() => {
    "use strict";

    const page = document.getElementById("booking-page");
    if (!page) return;

    const publicSlug = page.dataset.bookingSlug;
    const form = document.getElementById("booking-form");
    const canSubmit = Boolean(form && globalThis.crypto?.getRandomValues && typeof btoa === "function");

    const api = "/api/method/rental_welcome.rental_inquiries.api.booking.";
    const csrf = document.querySelector('meta[name="booking-csrf-token"]')?.content;
    const status = document.getElementById("booking-status");
    const fallback = document.getElementById("booking-fallback");
    const fields = form?.elements;
    const submit = fields?.submit;
    const company = document.getElementById("company-field");
    const result = document.getElementById("booking-result");
    const vehicle = document.getElementById("booking-vehicle");
    const dates = document.getElementById("booking-dates-result");
    const state = document.getElementById("booking-state");
    const retry = document.getElementById("booking-retry");
    const newRequest = document.getElementById("booking-new");
    const cancelStart = document.getElementById("booking-cancel-start");
    const confirmation = document.getElementById("booking-confirmation");
    const cancelSubmit = document.getElementById("booking-cancel-submit");
    const cancelBack = document.getElementById("booking-cancel-back");
    const storageNote = document.getElementById("booking-storage-note");
    const storageKey = "auto-yuta:booking:" + publicSlug;
    const statusMessages = new Map([
        ["Новая", "Заявка сохранена и ожидает подтверждения. Повторно отправлять её не нужно."],
        ["Подтверждена", "Бронь подтверждена. Если письмо с PDF не пришло, позвоните нам."],
        ["Отменена", "Бронь отменена."],
        ["Отказ", "В бронировании отказано."],
        ["Выдана", "Автомобиль выдан."]
    ]);
    let requestToken = readToken();
    let pending = false;
    let storageAvailable = true;

    function announce(message) {
        status.textContent = message;
    }

    function readToken() {
        try {
            const saved = localStorage.getItem(storageKey);
            return /^[A-Za-z0-9_-]{43}$/.test(saved) ? saved : null;
        } catch {
            return null;
        }
    }

    function storeToken() {
        try {
            localStorage.setItem(storageKey, requestToken);
            storageAvailable = true;
        } catch {
            storageAvailable = false;
        }
    }

    async function post(method, values, failureMessage) {
        const headers = {"Content-Type": "application/json", Accept: "application/json"};
        if (csrf) headers["X-Frappe-CSRF-Token"] = csrf;

        let response;
        let payload;
        try {
            response = await fetch(api + method, {
                method: "POST",
                headers,
                body: JSON.stringify(values),
                credentials: "same-origin",
                cache: "no-store",
                redirect: "error",
                referrerPolicy: "no-referrer"
            });
            payload = await response.json();
        } catch {
            throw new Error(failureMessage);
        }
        const data = payload?.message;
        if (!response.ok) {
            const publicMessage = typeof data === "string" && data.length <= 300 && !payload.exc
                ? data
                : failureMessage;
            const error = new Error(publicMessage);
            error.status = response.status;
            throw error;
        }
        if (!data?.vehicle || typeof data.status !== "string") throw new Error(failureMessage);
        return data;
    }

    function updateCompany() {
        const isCompany = fields.customer_type.value === "Организация";
        company.hidden = !isCompany;
        fields.company_name.required = isCompany;
    }

    function checkDates() {
        const start = fields.issue_date.value;
        const end = fields.expected_return_date;
        end.min = start;
        end.setCustomValidity(start && end.value && end.value < start
            ? "Дата возврата должна быть такой же или более поздней, чем дата выдачи."
            : "");
    }

    function showDate(value) {
        if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return "—";
        return value.split("-").reverse().join(".");
    }

    function showResult(data) {
        const car = data.vehicle;
        vehicle.textContent = [car.brand, car.model, car.registration_plate].join(" ");
        dates.textContent = showDate(data.issue_date) + " — " + showDate(data.expected_return_date);
        state.textContent = data.status;
        cancelStart.hidden = data.cancellation_allowed !== true;
        confirmation.hidden = true;
        newRequest.hidden = !canSubmit || !["Отменена", "Отказ", "Выдана"].includes(data.status);
        storageNote.hidden = storageAvailable;
        retry.hidden = true;
        if (form) form.hidden = true;
        result.hidden = false;
        announce(statusMessages.get(data.status) || "");
        result.focus();
    }

    function showForm() {
        result.hidden = true;
        retry.hidden = true;
        if (!canSubmit) return;
        form.hidden = false;
        submit.disabled = false;
    }

    async function checkExistingRequest() {
        if (pending) return;
        pending = true;
        retry.hidden = true;
        announce("Проверяем статус заявки…");
        const failureMessage = "Не удалось проверить статус заявки. Повторите проверку или позвоните менеджеру.";
        try {
            const data = await post("get_request", {request_token: requestToken}, failureMessage);
            showResult(data);
        } catch (error) {
            if (error.status === 404) {
                announce("");
                showForm();
            } else {
                announce(error.message);
                retry.hidden = false;
                retry.focus();
            }
        } finally {
            pending = false;
        }
    }

    if (canSubmit) {
        fields.customer_type.addEventListener("change", updateCompany);
        fields.issue_date.addEventListener("input", checkDates);
        fields.expected_return_date.addEventListener("input", checkDates);
        updateCompany();
        checkDates();
        globalThis.addEventListener("pageshow", () => {
            updateCompany();
            checkDates();
        });
        form.addEventListener("submit", submitApplication);
    }

    async function submitApplication(event) {
        event.preventDefault();
        if (pending || form.hidden) return;
        checkDates();
        if (!fields.expected_return_date.reportValidity()) return;

        pending = true;
        submit.disabled = true;
        announce("Отправляем заявку…");
        const failureMessage = "Не удалось получить ответ о заявке. Повторите отправку, сохранив эту страницу открытой.";
        try {
            requestToken ||= readToken();
            if (!requestToken) {
                const bytes = crypto.getRandomValues(new Uint8Array(32));
                requestToken = btoa(String.fromCharCode(...bytes))
                    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
            }
            storeToken();
            const values = Object.fromEntries(new FormData(form).entries());
            if (values.customer_type !== "Организация") values.company_name = "";
            const data = await post("submit_request", {
                ...values,
                public_slug: publicSlug,
                request_token: requestToken
            }, failureMessage);
            showResult(data);
        } catch (error) {
            announce(error.message || failureMessage);
        } finally {
            pending = false;
            submit.disabled = form.hidden;
        }
    }

    retry.addEventListener("click", checkExistingRequest);
    cancelStart.addEventListener("click", () => {
        if (pending) return;
        cancelStart.hidden = true;
        confirmation.hidden = false;
        cancelSubmit.focus();
    });
    cancelBack.addEventListener("click", () => {
        if (pending) return;
        confirmation.hidden = true;
        cancelStart.hidden = false;
        cancelStart.focus();
    });

    cancelSubmit.addEventListener("click", async () => {
        if (pending || confirmation.hidden) return;
        pending = true;
        cancelSubmit.disabled = true;
        cancelBack.disabled = true;
        announce("Отменяем заявку…");
        const failureMessage = "Не удалось получить ответ об отказе. Повторите запрос или обновите страницу.";
        try {
            const data = await post("cancel_request", {request_token: requestToken}, failureMessage);
            showResult(data);
        } catch (error) {
            announce(error.message);
        } finally {
            pending = false;
            cancelSubmit.disabled = false;
            cancelBack.disabled = false;
        }
    });

    newRequest.addEventListener("click", () => {
        if (pending || newRequest.hidden) return;
        try {
            if (readToken() === requestToken) localStorage.removeItem(storageKey);
        } catch {
            announce("Не удалось очистить сохранённую заявку. Позвоните менеджеру, чтобы оформить новую.");
            return;
        }
        requestToken = null;
        form.reset();
        updateCompany();
        checkDates();
        announce("");
        showForm();
        fields.customer_name?.focus();
    });

    fallback.hidden = canSubmit;
    if (requestToken) {
        checkExistingRequest();
    } else {
        showForm();
    }
})();
