// ZKT Integration - desk colour per site (runs on every desk page).
(function () {
	const STYLE_ID = "zkt-site-colour";
	const LABEL_ID = "zkt-site-label";
	// Each part of the screen and the theme variables that draw it. "bar" parts take the
	// stronger mix, the others the lighter one.
	const PARTS = {
		sidebar: { bar: ["--desk-sidebar-bg", "--surface-sidebar"] },
		header: { bar: ["--navbar-bg", "--surface-menu-bar"] },
		page: { page: ["--bg-color"] },
		cards: { page: ["--fg-color", "--card-bg"] },
		dialogs: { page: ["--modal-bg", "--popover-bg", "--surface-modal"] },
	};
	const SOFT = ["--control-bg", "--btn-default-bg", "--subtle-accent", "--subtle-fg", "--sidebar-select-color", "--fg-hover-color", "--surface-gray-2"];
	const SOFTER = ["--btn-default-hover-bg", "--control-bg-on-gray", "--surface-gray-3"];
	const AREAS = {
		"Sidebar and Header": ["sidebar", "header"],
		"Bars Only": ["sidebar", "header"],
		"Sidebar Only": ["sidebar"],
		"Page Header Only": ["header"],
		"Navbar Only": ["header"],
		"Page Background Only": ["page"],
	};
	const parts_of = (cfg) => cfg.parts || AREAS[cfg.area] || ["sidebar", "header", "page", "cards", "controls", "dialogs"];

	function block(cfg, base, levels, dark) {
		const mix = (p) => `color-mix(in srgb, ${cfg.hex} ${p}%, ${base})`;
		const on = new Set(parts_of(cfg));
		const out = [];
		for (const [part, vars] of Object.entries(PARTS)) {
			if (!on.has(part)) continue;
			(vars.page || []).forEach((v) => out.push(`${v}:${mix(levels[0])};`));
			(vars.bar || []).forEach((v) => out.push(`${v}:${mix(levels[1])};`));
		}
		// the page header is drawn on the page colour; alone it takes the bar mix
		if (on.has("header")) out.push(`--zkt-head-bg:${on.has("page") ? "var(--bg-color)" : mix(levels[1])};`);
		if (on.has("controls")) {
			// neutral greys turn muddy on a tinted page, so inputs and buttons lean the same way
			const grey = dark ? "#2a2a2a" : "#f0f0f0";
			SOFT.forEach((v) => out.push(`${v}:color-mix(in srgb, ${cfg.hex} ${levels[0] + 5}%, ${grey});`));
			SOFTER.forEach((v) => out.push(`${v}:color-mix(in srgb, ${cfg.hex} ${levels[0] + 10}%, ${grey});`));
		}
		if (on.has("page") || on.has("cards")) {
			out.push(
				dark
					? `--border-color:color-mix(in srgb, ${cfg.hex} 35%, #2a2a2a);--sidebar-border-color:color-mix(in srgb, ${cfg.hex} 35%, #2a2a2a);`
					: `--border-color:color-mix(in srgb, ${cfg.hex} ${levels[0] + 8}%, #ededed);`
			);
		}
		return out.join("");
	}

	// ---- a shade of the colour that text stays readable on
	const channel = (c) => ((c /= 255) <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
	const rgb = (hex) => {
		let h = String(hex).replace("#", "");
		if (h.length === 3) h = [...h].map((c) => c + c).join("");
		return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
	};
	const luminance = ([r, g, b]) => 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);

	// on="light": dark enough for white text. on="dark": light enough for black text.
	function readable(hex, on) {
		const target = on === "dark" ? 255 : 0;
		const other = on === "dark" ? luminance([23, 23, 23]) : 1;
		let c = rgb(hex);
		for (let i = 0; i < 40; i++) {
			const l = luminance(c);
			if ((Math.max(l, other) + 0.05) / (Math.min(l, other) + 0.05) >= (on === "dark" ? 7 : 4.6)) break;
			c = c.map((x) => Math.round(x + (target - x) * 0.06));
		}
		return `#${c.map((x) => x.toString(16).padStart(2, "0")).join("")}`;
	}

	function button_vars(hex, on) {
		const shade = readable(hex, on);
		return `--btn-primary:${shade};--primary:${shade};--primary-color:${shade};--border-primary:${shade};`;
	}

	function build_css(cfg) {
		let css;
		if (cfg.dark) {
			css = `:root[data-theme]{${block(cfg, "#ffffff", cfg.light)}}` + `:root[data-theme="dark"]{${block(cfg, "#141414", cfg.dark, true)}}`;
		} else {
			css = `:root[data-theme="light"]{${block(cfg, "#ffffff", cfg.light)}}`;
		}
		if (cfg.buttons) {
			css += `:root[data-theme]{${button_vars(cfg.hex, "light")}}`;
			css += `:root[data-theme="dark"]{${button_vars(cfg.hex, "dark")}}`;
		}
		// for other parts that use the colour, e.g. the selected sidebar item
		css += `:root{--zkt-hex:${cfg.hex};--zkt-strong:${readable(cfg.hex, "light")};}`;
		css += `:root[data-theme="dark"]{--zkt-strong:${readable(cfg.hex, "dark")};}`;
		if (cfg.accent) {
			css += `.page-head{box-shadow:inset 0 -2px 0 var(--zkt-strong) !important;}`;
		}
		if (cfg.stripes) {
			const stripe = `color-mix(in srgb, ${cfg.hex} 7%, transparent)`;
			css += `body{background-image:repeating-linear-gradient(135deg,transparent 0 18px,${stripe} 18px 36px);background-attachment:fixed;}`;
		}
		return css;
	}

	function label(cfg) {
		let el = document.getElementById(LABEL_ID);
		if (!cfg || !cfg.label) {
			el && el.remove();
			return;
		}
		if (!el) {
			el = document.createElement("div");
			el.id = LABEL_ID;
			document.body.appendChild(el);
		}
		const slug = (text) => String(text || "").toLowerCase().replace(/\s+/g, "-");
		const style = slug(cfg.label_style || "Pill");
		const where = style === "pill" ? ` zkt-at-${slug(cfg.label_position || "Top Centre")}` : "";
		el.className = `zkt-site-label zkt-label-${style}${where}${cfg.label_pulse ? " zkt-pulse" : ""}`;
		el.style.setProperty("--zkt-label", cfg.label_colour || readable(cfg.hex, "light"));
		el.textContent = cfg.label;
	}

	function watermark(cfg) {
		let el = document.getElementById("zkt-watermark");
		if (!cfg || !cfg.watermark) {
			el && el.remove();
			return;
		}
		if (!el) {
			el = document.createElement("div");
			el.id = "zkt-watermark";
			el.setAttribute("aria-hidden", "true");
			document.body.appendChild(el);
		}
		el.className = `zkt-watermark zkt-wm-${String(cfg.watermark_strength || "Faint").toLowerCase()}`;
		el.innerHTML = "";
		for (let i = 0; i < 12; i++) {
			const span = document.createElement("span");
			span.textContent = cfg.watermark;
			el.appendChild(span);
		}
	}

	let title_watch = null;
	function prefix_title(prefix) {
		const apply = () => {
			if (prefix && !document.title.startsWith(prefix + " ")) document.title = `${prefix} ${document.title}`;
		};
		if (title_watch) title_watch.disconnect();
		if (!prefix) return;
		apply();
		const node = document.querySelector("head > title");
		if (node) {
			title_watch = new MutationObserver(apply);
			title_watch.observe(node, { childList: true, characterData: true, subtree: true });
		}
	}

	function favicon(cfg) {
		const links = document.querySelectorAll("link[rel~='icon']");
		if (!cfg || !cfg.favicon) {
			links.forEach((l) => l.dataset.zktOriginal && (l.href = l.dataset.zktOriginal));
			return;
		}
		const c = document.createElement("canvas");
		c.width = c.height = 32;
		const g = c.getContext("2d");
		g.fillStyle = cfg.hex;
		g.beginPath();
		g.arc(16, 16, 15, 0, Math.PI * 2);
		g.fill();
		g.fillStyle = "#fff";
		g.font = "bold 16px sans-serif";
		g.textAlign = "center";
		g.textBaseline = "middle";
		g.fillText(((cfg.label || "T")[0] || "T").toUpperCase(), 16, 17);
		links.forEach((l) => {
			l.dataset.zktOriginal = l.dataset.zktOriginal || l.href;
			l.href = c.toDataURL();
		});
	}

	// draw one colour, now
	function paint(cfg) {
		let style = document.getElementById(STYLE_ID);
		if (!cfg) {
			style && style.remove();
			if (document.body) {
				label(null);
				favicon(null);
				watermark(null);
			}
			prefix_title("");
			return;
		}
		if (!style) {
			style = document.createElement("style");
			style.id = STYLE_ID;
			document.head.appendChild(style);
		}
		style.textContent = build_css(cfg);
		if (document.body) {
			label(cfg);
			favicon(cfg);
			watermark(cfg);
		}
		prefix_title(cfg.title_prefix);
	}

	// ---- automatic changes
	// The boot carries every change of the coming days. The browser waits for the next one, so
	// nothing is requested when the colour changes and everyone switches together.
	const DAY = 86400000;
	let timer = null;
	let live = null; // the config being followed
	let shown = null; // what was painted last
	let night = null; // the last dark/light switch that was made

	function step_at(cfg, when) {
		let found = (cfg.schedule || [])[0];
		for (const step of cfg.schedule || []) if (step.t <= when) found = step;
		return found;
	}

	function next_step(cfg, when) {
		return (cfg.schedule || []).find((step) => step.t > when);
	}

	// What a config means at this moment: the fixed colour, or the step that is due.
	function resolve(cfg, when = Date.now()) {
		const step = cfg && cfg.auto && step_at(cfg, when);
		if (!step) return cfg;
		return { ...cfg, hex: step.hex, name: step.name, why: step.why, label: step.label || cfg.label, night: step.dark };
	}

	function follow() {
		clearTimeout(timer);
		if (!live) return;
		const now = Date.now();
		const cfg = resolve(live, now);
		const key = JSON.stringify([cfg.hex, cfg.label, cfg.watermark]);
		if (key !== shown) {
			if (shown) fade();
			paint(cfg);
			shown = key;
			window.$ && $(document).trigger("zkt-colour-change", [cfg]);
		}
		theme(cfg.night);
		if (!live.auto) return;
		if (live.until - now < 2 * DAY) renew();
		const next = next_step(live, now);
		// At most an hour: timers stop while a laptop sleeps, and very long ones overflow.
		timer = setTimeout(follow, Math.min(next ? next.t - now + 50 : 3600000, 3600000));
	}

	let renewing = 0;
	function renew() {
		if (!window.frappe || !frappe.xcall || Date.now() - renewing < 600000) return;
		renewing = Date.now();
		frappe.xcall("zkt_integration.site_colour.my_config").then(apply, () => {});
	}

	function fade() {
		document.documentElement.classList.add("zkt-fading");
		setTimeout(() => document.documentElement.classList.remove("zkt-fading"), 900);
	}

	// Only at the change itself, so a theme picked by hand stays until the next one.
	function theme(is_night) {
		if (is_night == null) {
			if (night) set_theme(false);
			night = null;
			return;
		}
		if (Boolean(is_night) === night) return;
		const first = night === null;
		night = Boolean(is_night);
		if (night || !first) set_theme(night);
	}

	let own_theme = null; // what the user had before the night began
	function set_theme(dark) {
		const root = document.documentElement;
		const mode = root.getAttribute("data-theme-mode") || "light";
		if (dark) own_theme = mode;
		else if (mode !== "dark" || !own_theme) return; // picked another theme by hand meanwhile
		const next = dark ? "dark" : own_theme;
		const system = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
		root.setAttribute("data-theme-mode", next);
		root.setAttribute("data-theme", next === "automatic" ? system : next);
	}

	function apply(cfg) {
		live = cfg || null;
		if (!cfg) {
			clearTimeout(timer);
			paint(null);
			theme(null);
			shown = null;
			return;
		}
		shown = null;
		follow();
	}

	document.addEventListener("visibilitychange", () => !document.hidden && follow());

	window.zkt = window.zkt || {};
	window.zkt.apply_colour = apply;
	window.zkt.preview_colour = (cfg) => {
		clearTimeout(timer);
		paint(cfg);
	};
	window.zkt.resolve_colour = resolve;
	window.zkt.next_colour_step = next_step;
	window.zkt.colour_css = build_css;

	const boot_cfg = () => (window.frappe && frappe.boot ? frappe.boot.zkt_colour : null);
	apply(boot_cfg());
	document.addEventListener("DOMContentLoaded", () => apply(boot_cfg()));
	if (window.$) $(document).on("startup", () => apply(boot_cfg()));
})();

// ZKT Integration - role duplication dialogs (used on the Role form and the hub).
(function () {
	const M = "zkt_integration.roles.";
	window.zkt = window.zkt || {};

	zkt.duplicate_role = function (source, after) {
		const d = new frappe.ui.Dialog({
			title: __("Duplicate Role"),
			fields: [
				{ fieldname: "source_role", fieldtype: "Link", options: "Role", label: __("Copy From"), reqd: 1, default: source || "" },
				{ fieldname: "new_role", fieldtype: "Data", label: __("New Role Name"), reqd: 1, default: source ? `${source} Copy` : "" },
				{ fieldname: "info", fieldtype: "HTML" },
				{ fieldname: "sb", fieldtype: "Section Break", label: __("Also copy") },
				{ fieldname: "copy_pages", fieldtype: "Check", label: __("Page and Report access"), default: 1 },
				{ fieldname: "copy_workspaces", fieldtype: "Check", label: __("Workspace access"), default: 1 },
				{ fieldname: "cb", fieldtype: "Column Break" },
				{ fieldname: "copy_users", fieldtype: "Check", label: __("Give it to the same users"), default: 0 },
				{ fieldname: "copy_profiles", fieldtype: "Check", label: __("Add it to the same Role Profiles"), default: 0 },
			],
			primary_action_label: __("Create Role"),
			primary_action(v) {
				frappe.call({
					method: M + "duplicate_role",
					args: v,
					freeze: true,
					freeze_message: __("Copying permissions..."),
					callback(r) {
						if (!r.message) return;
						d.hide();
						const s = r.message;
						frappe.msgprint({
							title: __("Role created"),
							indicator: "green",
							message: __("{0} now has the permissions of {1}: {2} DocTypes, {3} pages, {4} reports, {5} workspaces, {6} users.", [
								`<b>${frappe.utils.escape_html(s.role)}</b>`,
								frappe.utils.escape_html(v.source_role),
								s.doctypes, s.pages, s.reports, s.workspaces, s.users,
							]),
							primary_action: { label: __("Open Role"), action: () => frappe.set_route("Form", "Role", s.role) },
						});
						after && after(s);
					},
				});
			},
		});
		const show_info = (role) => {
			if (!role) return d.fields_dict.info.$wrapper.empty();
			frappe.call(M + "role_summary", { role }).then((r) => {
				const s = r.message || {};
				d.fields_dict.info.$wrapper.html(
					`<div class="zkt-chips">${[
						[s.doctypes, __("DocTypes")], [s.users, __("users")], [s.workspaces, __("workspaces")], [s.profiles, __("role profiles")],
					].map(([n, t]) => `<span class="zkt-chip"><b>${n || 0}</b> ${t}</span>`).join("")}</div>`
				);
			});
		};
		d.fields_dict.source_role.df.onchange = () => {
			const v = d.get_value("source_role");
			show_info(v);
			if (v && !d.get_value("new_role")) d.set_value("new_role", `${v} Copy`);
		};
		d.show();
		show_info(source);
	};

	zkt.compare_roles = function (role_a) {
		const d = new frappe.ui.Dialog({
			title: __("Compare Roles"),
			size: "large",
			fields: [
				{ fieldname: "role_a", fieldtype: "Link", options: "Role", label: __("Role A"), reqd: 1, default: role_a || "" },
				{ fieldname: "cb", fieldtype: "Column Break" },
				{ fieldname: "role_b", fieldtype: "Link", options: "Role", label: __("Role B"), reqd: 1 },
				{ fieldname: "sb", fieldtype: "Section Break" },
				{ fieldname: "out", fieldtype: "HTML" },
			],
			primary_action_label: __("Compare"),
			primary_action(v) {
				frappe.call(M + "compare_roles", v).then((r) => {
					const m = r.message, esc = frappe.utils.escape_html;
					const rows = m.diff.map((x) => `<tr><td>${esc(x.doctype)}</td>
						<td>${x.missing === "a" ? `<span class="text-muted">${__("no access")}</span>` : x.only_a.join(", ")}</td>
						<td>${x.missing === "b" ? `<span class="text-muted">${__("no access")}</span>` : x.only_b.join(", ")}</td></tr>`).join("");
					d.fields_dict.out.$wrapper.html(`
						<div class="zkt-chips"><span class="zkt-chip"><b>${m.a}</b> ${esc(v.role_a)}</span>
						<span class="zkt-chip"><b>${m.b}</b> ${esc(v.role_b)}</span>
						<span class="zkt-chip"><b>${m.same}</b> ${__("identical")}</span>
						<span class="zkt-chip"><b>${m.diff.length}</b> ${__("different")}</span></div>
						${rows ? `<div class="zkt-table-wrap"><table class="table table-sm zkt-table"><thead><tr><th>${__("DocType")}</th>
						<th>${__("Only {0}", [esc(v.role_a)])}</th><th>${__("Only {0}", [esc(v.role_b)])}</th></tr></thead><tbody>${rows}</tbody></table></div>`
						: `<p class="text-muted">${__("Both roles have the same rights.")}</p>`}`);
				});
			},
		});
		d.show();
	};
})();

// ZKT Integration - device tools (used on ZKT Settings and the hub).
window.zkt = window.zkt || {};
zkt.device = zkt.device || {};
zkt.device.sync = function (id, after) {
	frappe.call({
		method: "zkt_integration.sync.collect_now",
		args: { force: 1, device_id: id || null },
		freeze: !!id,
		freeze_message: __("Reading {0}...", [id || ""]),
	}).then((r) => {
		const t = ((r.message || {}).totals) || {};
		frappe.show_alert({ message: __("Sync finished: {0} check-ins added.", [t.added || 0]), indicator: "green" });
		after && after(r.message);
	});
};

zkt.device.simple = function (id, method, done, after) {
	frappe.call({ method: "zkt_integration.sync." + method, args: { device_id: id }, freeze: true, freeze_message: __("Talking to {0}...", [id]) }).then(() => {
		frappe.show_alert({ message: done, indicator: "green" });
		after && after();
	});
};

zkt.device.test = function (id, after) {
	frappe.call({ method: "zkt_integration.sync." + "test_connection", args: { device_id: id }, freeze: true, freeze_message: __("Connecting to {0}...", [id]) }).then((r) => {
		const i = r.message || {}, esc = frappe.utils.escape_html;
		const drift = i.drift_seconds == null ? "" : Math.abs(i.drift_seconds) > 60 ? `<span class="text-danger">${__("{0} s off", [i.drift_seconds])}</span>` : __("in step");
		const rows = [
			[__("Model"), i.platform || i.name], [__("Serial"), i.serial], [__("Firmware"), i.firmware], [__("MAC"), i.mac],
			[__("Device time"), `${esc(i.device_time || "")} ${drift}`],
			[__("Users"), `${i.users} / ${i.users_cap || "?"}`], [__("Fingerprints"), i.fingers],
			[__("Punches stored"), `${i.records} / ${i.records_cap || "?"}`],
		];
		frappe.msgprint({
			title: __("{0} is reachable", [id]),
			indicator: "green",
			message: `<table class="table table-sm zkt-table">${rows.map(([k, v]) => `<tr><td class="text-muted">${k}</td><td>${typeof v === "string" && v.includes("<") ? v : esc(String(v ?? ""))}</td></tr>`).join("")}</table>`,
		});
		after && after();
	});
};

zkt.device.users = function (id) {
	frappe.call({ method: "zkt_integration.sync." + "device_users", args: { device_id: id }, freeze: true, freeze_message: __("Reading users from {0}...", [id]) }).then((r) => {
		const m = r.message || { users: [] }, esc = frappe.utils.escape_html;
		const linked = m.users.filter((u) => u.employee).length;
		const d = new frappe.ui.Dialog({ title: __("Users on {0}", [id]), size: "extra-large", fields: [{ fieldname: "t", fieldtype: "HTML" }] });
		const rows = m.users.map((u) => `<tr data-user="${esc(u.user_id)}">
			<td>${esc(u.user_id)}</td><td>${esc(u.name)}</td><td>${esc(u.privilege)}</td>
			<td>${u.employee ? `<a href="/app/employee/${encodeURIComponent(u.employee)}">${esc(u.employee)}</a> ${esc(u.employee_name)} <span class="text-muted">${esc(u.status)}</span>`
				: m.field === "name" ? `<span class="text-muted">${__("No match")}</span>` : `<button class="btn btn-xs btn-default zkt-link">${__("Link Employee")}</button>`}</td></tr>`).join("");
		d.fields_dict.t.$wrapper.html(`<div class="zkt-chips"><span class="zkt-chip"><b>${m.users.length}</b> ${__("users")}</span>
			<span class="zkt-chip"><span class="zkt-dot ok"></span>${linked} ${__("linked")}</span>
			<span class="zkt-chip"><span class="zkt-dot warn"></span>${m.users.length - linked} ${__("not linked")}</span></div>
			<div class="zkt-table-wrap"><table class="table table-sm zkt-table"><thead><tr><th>${__("User ID")}</th><th>${__("Name on device")}</th><th>${__("Role")}</th><th>${__("Employee")}</th></tr></thead><tbody>${rows}</tbody></table></div>`);
		d.$wrapper.on("click", ".zkt-link", function () {
			const $tr = $(this).closest("tr"), uid = $tr.attr("data-user");
			frappe.prompt([{ fieldname: "employee", fieldtype: "Link", options: "Employee", label: __("Employee"), reqd: 1 }], (v) => {
				frappe.call("zkt_integration.sync." + "link_employee", { employee: v.employee, device_user_id: uid }).then(() => {
					$tr.find("td:last").html(`<span class="zkt-dot ok"></span>${esc(v.employee)}`);
					frappe.show_alert({ message: __("Linked"), indicator: "green" });
				});
			}, __("Link user {0}", [uid]));
		});
		d.show();
	});
};

zkt.device.push = function (id) {
	const d = new frappe.ui.Dialog({
		title: __("Add Employees to {0}", [id]),
		fields: [
			{ fieldtype: "HTML", options: `<p class="text-muted">${__("Creates a user on the device for each active employee with a device ID who is not on it yet. Fingerprints are then enrolled on the device itself.")}</p>` },
			{ fieldname: "employees", fieldtype: "MultiSelectList", label: __("Only These Employees (optional)"), get_data: (txt) => frappe.db.get_link_options("Employee", txt) },
		],
		primary_action_label: __("Add"),
		primary_action(v) {
			d.hide();
			frappe.call({ method: "zkt_integration.sync." + "push_employees", args: { device_id: id, employees: (v.employees || []).length ? v.employees : null }, freeze: true, freeze_message: __("Adding users...") }).then((r) => {
				const m = r.message || {};
				frappe.msgprint(__("{0} added, {1} already on the device.", [(m.added || []).length, (m.skipped || []).length]) +
					((m.failed || []).length ? `<br><span class="text-danger">${__("Not added")}: ${frappe.utils.escape_html(m.failed.join(", "))}</span>` : ""));
			});
		},
	});
	d.show();
};

zkt.device.erase = function (id) {
	const d = new frappe.ui.Dialog({
		title: __("Clear Device Memory"),
		fields: [
			{ fieldtype: "HTML", options: `<p>${__("This erases every punch stored on {0}. Punches not synced yet cannot be recovered. Run a sync first.", [`<b>${frappe.utils.escape_html(id)}</b>`])}</p>` },
			{ fieldname: "confirm", fieldtype: "Data", label: __("Type the device name to confirm"), reqd: 1 },
		],
		primary_action_label: __("Erase"),
		primary_action(v) {
			if (v.confirm !== id) return frappe.msgprint(__("The name does not match. Nothing was erased."));
			d.hide();
			frappe.call({ method: "zkt_integration.sync." + "erase_device", args: { device_id: id, confirm: v.confirm }, freeze: true, freeze_message: __("Erasing...") }).then(() =>
				frappe.msgprint({ title: __("Clear Device Memory"), message: __("The memory of {0} was erased.", [frappe.utils.escape_html(id)]), indicator: "orange" })
			);
		},
	});
	d.show();
	d.get_primary_btn().removeClass("btn-primary").addClass("btn-danger");
};
