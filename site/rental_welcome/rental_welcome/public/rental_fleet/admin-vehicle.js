const wholeRublePriceControls = new WeakSet();

function useWholeRublePriceInput(control) {
    if (!control || wholeRublePriceControls.has(control)) return;
    const nativeParse = control.parse;
    control.parse = function (value) {
        if (typeof value === "string" && /^[+-]?[0-9]/.test(value.trim())) {
            const decimal = strip_number_groups(value.trim(), this.get_number_format());
            const parts = /^([+-]?)([0-9]+)\.([0-9]+)$/.exec(decimal);
            if (parts) {
                // Сначала округляем точные цифры. Целая часть Currency(21,9) помещается в Number.
                let rubles = BigInt(parts[2]);
                if (parts[3][0] >= "5") rubles += 1n;
                return Number(parts[1] === "-" ? -rubles : rubles);
            }
        }
        return nativeParse.call(this, value);
    };
    wholeRublePriceControls.add(control);
}

frappe.ui.form.on("Rental Vehicle", {
    refresh(frm) {
        useWholeRublePriceInput(frm.fields_dict.daily_rate);
        useWholeRublePriceInput(frm.fields_dict.asset_value);
        frm.fields_dict.photos.grid.update_docfield_property("working_file", "options", {
            // ControlAttach keeps the parent doctype and current document name.
            fieldname: null,
            make_attachments_public: 0,
            allow_toggle_private: false,
            allow_toggle_optimize: false,
            disable_file_browser: true,
            allow_web_link: false,
            allow_take_photo: false,
            restrictions: { allowed_file_types: ["image/png"], max_number_of_files: 1 },
        });
    },
});
