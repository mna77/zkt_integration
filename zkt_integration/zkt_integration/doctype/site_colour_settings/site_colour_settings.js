const ZKT_AUTO_FIELDS = [
	"auto_enabled", "auto_mode", "rotate_every", "change_at", "rotation_start", "colour_set", "rotation_order", "own_colours", "auto_dark", "dark_from", "dark_to",
	"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
	"january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
];
const ZKT_OWN = "My Own Selection";

const zkt_handlers = {
	onload(frm) {
		frappe.call("zkt_integration.site_colour.palette").then((r) => {
			frm.zkt = r.message || {};
			zkt_draw_all(frm);
		});
	},
	refresh(frm) {
		if (!frm.is_dirty()) frm.zkt_loaded = zkt_reload_key(frm);
		zkt_draw_all(frm);
		zkt_setup_check(frm);
		frm.add_custom_button(__("Preview"), () => zkt_preview(frm, true));
		frm.add_custom_button(__("Stop Preview"), () => zkt_live());
		if (frm.doc.enabled && frm.doc.auto_enabled && (frm.doc.auto_mode || "").startsWith("Rotate")) {
			frm.add_custom_button(__("Next Colour Now"), () => {
				if (frm.is_dirty()) return frappe.msgprint(__("Save your changes first."));
				frappe.call("zkt_integration.site_colour.next_colour").then((r) => {
					zkt.apply_colour(r.message);
					frm.reload_doc();
				});
			});
		}
	},
	after_save(frm) {
		zkt_live();
		zkt_draw_all(frm);
		// The sidebar, the notice and the Administrator's options are drawn when the desk loads.
		if (zkt_reload_key(frm) !== frm.zkt_loaded) {
			frappe.show_alert({ message: __("Reloading to show the changes..."), indicator: "blue" });
			setTimeout(() => location.reload(), 900);
		}
	},
	enabled: (frm) => zkt_changed(frm),
	colour: (frm) => zkt_changed(frm),
	custom_colour: (frm) => zkt_changed(frm),
	intensity: (frm) => zkt_changed(frm),
	apply_to: (frm) => zkt_preview(frm),
	dark_mode: (frm) => zkt_preview(frm),
	tint_buttons: (frm) => zkt_preview(frm),
	stripes: (frm) => zkt_preview(frm),
	show_label: (frm) => zkt_preview(frm),
	label_text: (frm) => zkt_preview(frm),
	label_style: (frm) => zkt_preview(frm),
	label_position: (frm) => zkt_preview(frm),
	label_colour: (frm) => zkt_preview(frm),
	label_pulse: (frm) => zkt_preview(frm),
	show_watermark: (frm) => zkt_preview(frm),
	watermark_text: (frm) => zkt_preview(frm),
	watermark_strength: (frm) => zkt_preview(frm),
	tint_sidebar: (frm) => zkt_preview(frm),
	tint_header: (frm) => zkt_preview(frm),
	tint_page: (frm) => zkt_preview(frm),
	tint_cards: (frm) => zkt_preview(frm),
	tint_controls: (frm) => zkt_preview(frm),
	tint_dialogs: (frm) => zkt_preview(frm),
	accent_line: (frm) => zkt_preview(frm),
	special_days_remove: (frm) => zkt_forecast(frm),
	time_slots_remove: (frm) => zkt_forecast(frm),
};
ZKT_AUTO_FIELDS.forEach((f) => {
	zkt_handlers[f] = (frm) => {
		if (f === "auto_enabled" && frm.doc.auto_enabled && !frm.doc.enabled) frm.set_value("enabled", 1);
		if (f === "colour_set" || f === "own_colours") zkt_own_picker(frm);
		zkt_forecast(frm);
	};
});
frappe.ui.form.on("Site Colour Settings", zkt_handlers);

const zkt_row = (frm) => zkt_forecast(frm);
frappe.ui.form.on("Site Colour Special Day", {
	occasion: zkt_row, from_date: zkt_row, to_date: zkt_row, every_year: zkt_row, colour: zkt_row, custom_colour: zkt_row,
});
frappe.ui.form.on("Site Colour Time Slot", { from_time: zkt_row, colour: zkt_row, custom_colour: zkt_row });

const ZKT_LIVE = ["tab_label", "sec_label", "show_label", "label_text", "label_style", "label_position", "label_colour", "label_pulse", "cb_label", "title_prefix", "tint_favicon",
	"sec_watermark", "show_watermark", "watermark_text", "cb_watermark", "watermark_strength"];
function zkt_reload_key(frm) {
	const fields = frm.meta.fields;
	const from = fields.findIndex((f) => f.fieldname === "tab_sidebar");
	const values = fields.filter((f, i) => i >= from || f.fieldname === "tint_active").filter((f) => !ZKT_LIVE.includes(f.fieldname) && !frappe.model.no_value_type.includes(f.fieldtype))
		.map((f) => {
			const v = frm.doc[f.fieldname];
			return Array.isArray(v) ? v.map((r) => r.workspace || r.role || r.user).join() : v;
		});
	return JSON.stringify(values);
}

function zkt_live() {
	return frappe.call("zkt_integration.site_colour.my_config").then((r) => zkt.apply_colour(r.message));
}

function zkt_levels(frm) {
	const all = (frm.zkt || {}).intensities || {};
	return all[frm.doc.intensity] || all.Light || [7, 20, 12, 26];
}

function zkt_hex(frm) {
	const d = frm.doc;
	return d.colour === "Custom" ? d.custom_colour || "#e03636" : ((frm.zkt || {}).colours || {})[d.colour] || "#e03636";
}

function zkt_changed(frm) {
	zkt_swatches(frm);
	zkt_preview(frm);
	zkt_forecast(frm);
}

function zkt_draw_all(frm) {
	zkt_swatches(frm);
	zkt_own_picker(frm);
	zkt_forecast(frm);
}

function zkt_preview(frm, force, hex) {
	const d = frm.doc;
	if (!force && !d.enabled) return;
	const l = zkt_levels(frm);
	const all = ["sidebar", "header", "page", "cards", "controls", "dialogs"];
	const presets = {
		"Sidebar and Header": ["sidebar", "header"], "Sidebar Only": ["sidebar"], "Page Header Only": ["header"], "Page Background Only": ["page"],
	};
	zkt.preview_colour({
		hex: hex || zkt_hex(frm),
		area: d.apply_to || "Whole Desk",
		parts: d.apply_to === "Choose Parts" ? all.filter((p) => d[`tint_${p}`]) : presets[d.apply_to] || all,
		light: [l[0], l[1]],
		dark: d.dark_mode === "Leave dark theme alone" ? null : [l[2], l[3]],
		stripes: d.stripes,
		accent: d.accent_line,
		buttons: d.tint_buttons,
		label: d.show_label ? d.label_text || "" : "",
		label_style: d.label_style,
		label_position: d.label_position,
		label_colour: d.label_colour,
		label_pulse: d.label_pulse,
		watermark: d.show_watermark ? d.watermark_text || d.label_text || "" : "",
		watermark_strength: d.watermark_strength,
		title_prefix: "",
	});
}

function zkt_tile(frm, name, hex, active) {
	const l = zkt_levels(frm);
	const mix = (p) => `color-mix(in srgb, ${hex} ${p}%, #fff)`;
	return `<button type="button" class="zkt-swatch ${active ? "active" : ""}" data-colour="${frappe.utils.escape_html(name)}" aria-pressed="${!!active}" style="--sw:${hex}">
		<i><b style="background:${mix(l[0])}"></b><b style="background:${mix(l[1])}"></b><b style="background:${hex}"></b></i>${frappe.utils.escape_html(__(name))}</button>`;
}

function zkt_swatches(frm) {
	const $w = frm.fields_dict.swatches && frm.fields_dict.swatches.$wrapper;
	if (!$w || !(frm.zkt || {}).colours) return;
	const d = frm.doc;
	const custom = d.custom_colour || "#888888";
	$w.html(`${d.auto_enabled && d.enabled ? `<div class="zkt-note">${__("The colour is changing automatically. See the Automatic tab. The colour below is used when no rule applies.")}</div>` : ""}
		<div class="zkt-swatches">${Object.entries(frm.zkt.colours).map(([n, hex]) => zkt_tile(frm, n, hex, d.colour === n)).join("")}
		<button type="button" class="zkt-swatch ${d.colour === "Custom" ? "active" : ""}" data-colour="Custom" style="--sw:${frappe.utils.escape_html(custom)}">
		<i><b style="background:conic-gradient(red,yellow,lime,cyan,blue,magenta,red)"></b></i>${__("Custom")}</button></div>`);
	$w.find(".zkt-swatch").on("click", function () {
		if (!frm.doc.enabled) frm.set_value("enabled", 1);
		frm.set_value("colour", $(this).attr("data-colour"));
	});
}

// Click colours in and out of the rotation.
function zkt_own_picker(frm) {
	const $w = frm.fields_dict.own_picker && frm.fields_dict.own_picker.$wrapper;
	if (!$w || !(frm.zkt || {}).colours) return;
	if (frm.doc.colour_set !== ZKT_OWN) return $w.empty();
	const picked = (frm.doc.own_colours || "").split(/[,\n]+/).map((x) => x.trim()).filter(Boolean);
	$w.html(`<div class="zkt-swatches small">${Object.entries(frm.zkt.colours).map(([n, hex]) => zkt_tile(frm, n, hex, picked.includes(n))).join("")}</div>`);
	$w.find(".zkt-swatch").on("click", function () {
		const name = $(this).attr("data-colour");
		const next = picked.includes(name) ? picked.filter((x) => x !== name) : [...picked, name];
		frm.set_value("own_colours", next.join(", "));
	});
}

// The next two weeks, worked out by the server from the form as it stands, saved or not.
const zkt_forecast = frappe.utils.debounce((frm) => {
	const field = frm.fields_dict.forecast;
	if (!field || !frm.doc.auto_enabled) return;
	frappe.call({ method: "zkt_integration.site_colour.forecast", args: { doc: frm.doc, days: 14 }, freeze: false }).then((r) => {
		const esc = frappe.utils.escape_html;
		const today = frappe.datetime.get_today();
		const days = (r.message || []).map((d) => {
			const on = frappe.datetime.str_to_obj(d.date);
			const parts = d.parts.map((p) => `<b style="background:${esc(p.hex)}" data-hex="${esc(p.hex)}"
				title="${esc(`${p.time} ${__(p.name)}${p.why ? ` (${p.why})` : ""}`)}"></b>`).join("");
			const first = d.parts[0] || {};
			const text = d.parts.length > 1 ? __("{0} colours", [new Set(d.parts.map((p) => p.hex)).size]) : __(first.label || first.name || "");
			return `<div class="zkt-day ${d.date === today ? "today" : ""}"><span>${esc(on.toLocaleDateString(undefined, { weekday: "short" }))} ${on.getDate()}</span>
				<i>${parts}</i><small title="${esc(text)}">${esc(text)}</small></div>`;
		}).join("");
		field.$wrapper.html(`<div class="zkt-forecast-title">${__("Next 14 days")}</div><div class="zkt-forecast">${days}</div>
			<div class="zkt-small">${__("Click a colour to see it on the desk.")}</div>`);
		field.$wrapper.find("[data-hex]").on("click", function () {
			zkt_preview(frm, true, $(this).attr("data-hex"));
		});
	});
}, 300);

// Is this site and this browser up to date? Shown on the Sidebar tab.
function zkt_setup_check(frm) {
	const field = frm.fields_dict.setup_check;
	if (!field) return;
	frappe.call({ method: "zkt_integration.desk_options.check_setup", freeze: false }).then((r) => {
		const d = r.message || {};
		const css = getComputedStyle(document.documentElement).getPropertyValue("--zkt-css-version").replace(/["'\s]/g, "");
		const tables_css = getComputedStyle(document.documentElement).getPropertyValue("--zkt-tables-css").replace(/["'\s]/g, "");
		const files = {
			"sidebar.js": zkt.sidebar_js_version,
			"desk.js": zkt.desk_js_version,
			"tables.js": zkt.tables_js_version,
			"sidebar.css": css,
			"tables.css": tables_css,
		};
		const old = Object.entries(files).filter(([, v]) => v !== d.version).map(([k, v]) => `${k} (${v || __("not loaded")})`);
		const migrate = d.installed && d.installed !== d.version;
		const problems = d.problems || [];
		const ok = !old.length && !migrate && !d.missing.length && !problems.length;
		const esc = frappe.utils.escape_html;
		const rows = [];
		problems.forEach((p) => rows.push(`<li>${frappe.utils.escape_html(p)}</li>`));
		if (old.length) {
			rows.push(`<li>${__("This browser has old files: {0}. Run {1}, then reload with Ctrl+Shift+R.", [esc(old.join(", ")), "<code>bench build --app zkt_integration</code>"])}</li>`);
		}
		if (migrate) {
			rows.push(`<li>${__("The site was set up with version {0}. Run {1}.", [esc(d.installed), "<code>bench --site " + esc(frappe.boot.sitename) + " migrate</code>"])}</li>`);
		}
		if (d.missing.length) {
			rows.push(`<li>${__("{0} settings were never saved on this site, so their defaults are used. Repair stores them.", [d.missing.length])}</li>`);
		}
		field.$wrapper.html(`<div class="zkt-setup ${ok ? "ok" : "warn"}">
			<b>${ok ? __("Setup check: everything is up to date") : __("Setup check")}</b>
			<span class="zkt-small"> · ${__("version")} ${esc(d.version || "")}</span>
			${rows.length ? `<ul>${rows.join("")}</ul>` : ""}
			${d.missing.length ? `<button class="btn btn-xs btn-default" data-repair>${__("Repair Settings")}</button>` : ""}
		</div>`);
		field.$wrapper.find("[data-repair]").on("click", () =>
			frappe.call("zkt_integration.desk_options.repair").then((res) => {
				frappe.show_alert({ message: __("{0} settings stored. Reloading...", [(res.message || []).length]), indicator: "green" });
				setTimeout(() => location.reload(), 900);
			})
		);
	});
}
