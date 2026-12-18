frappe.pages["zkt-hub"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("ZKT Hub"), single_column: true });
	wrapper.zkt_page = page;
	wrapper.zkt_root = $(`<div class="zkt-hub"><div class="zkt-empty">${__("Loading...")}</div></div>`).appendTo(page.main);
	page.set_primary_action(__("Sync Now"), () => zkt.device.sync(null, () => zkt_hub_load(wrapper)), "refresh");
	page.add_inner_button(__("Settings"), () => frappe.set_route("Form", "ZKT Settings"));
	page.add_inner_button(__("Punch Report"), () => frappe.set_route("query-report", "ZKT Punch Report"));
	page.add_menu_item(__("Activity Log"), () => frappe.set_route("List", "ZKT Attendance Log"));
	page.add_menu_item(__("Site Colour Settings"), () => frappe.set_route("Form", "Site Colour Settings"));
	page.add_menu_item(__("Refresh"), () => zkt_hub_load(wrapper));
	frappe.realtime.on("zkt_sync_progress", (s) => {
		if (s && s.state !== "running") zkt_hub_load(wrapper);
		else zkt_hub_progress(wrapper, s);
	});
	zkt_hub_load(wrapper);
};

frappe.pages["zkt-hub"].on_page_show = function (wrapper) {
	if (wrapper.zkt_root && wrapper.zkt_loaded) zkt_hub_load(wrapper);
};

function zkt_hub_load(wrapper) {
	frappe.call("zkt_integration.hub.data").then((r) => {
		wrapper.zkt_loaded = true;
		wrapper.zkt_data = r.message || {};
		zkt_hub_render(wrapper);
	});
}

function zkt_hub_progress(wrapper, s) {
	const $p = wrapper.zkt_root && wrapper.zkt_root.find(".zkt-sync-card");
	if (!$p || !$p.length) return;
	$p.find(".zkt-sync-body").html(`<div class="zkt-progress"><span style="width:${s.percent || 1}%"></span></div>
		<div class="zkt-small">${frappe.utils.escape_html(s.description || "")}</div>`);
}

function zkt_ago(value) {
	return value ? frappe.datetime.comment_when(value) : __("never");
}

function zkt_hub_render(wrapper) {
	const d = wrapper.zkt_data, esc = frappe.utils.escape_html, $root = wrapper.zkt_root;
	const devices = d.devices || [];
	const enabled = devices.filter((x) => x.enabled);
	const ok = enabled.filter((x) => x.last_run && !x.fail_count).length;
	const warn = [];
	if (!d.hrms) warn.push(__("The HR app is not installed on this site, so attendance cannot be synced. Desk colour and role tools still work."));
	if (!d.pyzk) warn.push(__("The Python package pyzk is missing. On the server run: bench pip install pyzk"));
	if (d.hrms && d.active && d.linked < d.active) warn.push(__("{0} active employees have no device ID yet.", [d.active - d.linked]));

	const t = d.today || { in: 0, out: 0, other: 0 };
	const kpi = (title, num, small, route, cls = "") =>
		`<div class="zkt-card ${route ? "clickable" : ""} ${cls}" ${route ? `data-route="${esc(route)}"` : ""}>
			<h6>${title}</h6><div class="zkt-num">${num}</div><div class="zkt-small">${small}</div></div>`;

	const s = d.status || {};
	const tone = s.state === "failed" ? "bad" : (s.lines || []).some((l) => /^\[(PROBLEM|WARNING)\]/.test(l)) ? "warn" : s.state ? "ok" : "";
	const sync_body = s.state === "running"
		? `<div class="zkt-progress"><span style="width:${s.percent || 1}%"></span></div><div class="zkt-small">${esc(s.description || "")}</div>`
		: s.state
			? `<div><span class="zkt-dot ${tone}"></span>${s.state === "failed" ? __("Could not finish") : __("Finished")} · ${esc(s.finished || "")}</div>
			   <div class="zkt-small">${__("{0} added", [(s.totals || {}).added || 0])} · ${s.trigger === "schedule" ? __("automatic") : __("manual")} · ${s.took_seconds ?? "-"} s</div>`
			: `<div class="zkt-small">${__("No sync has run yet.")}</div>`;

	const week = d.week || [];
	const peak = Math.max(1, ...week.map((w) => w.in + w.out + w.other));
	const bars = week.map((w) => `<div title="${esc(w.day)}: ${w.in} IN, ${w.out} OUT">
		<span class="in" style="height:${(70 * (w.in + w.other)) / peak}%"></span><span class="out" style="height:${(70 * w.out) / peak}%"></span>
		${frappe.datetime.str_to_obj(w.day).toLocaleDateString(undefined, { weekday: "short" })}</div>`).join("");

	const colour = (d.colour && zkt.resolve_colour(d.colour)) || {};
	const auto = d.colour_on && colour.auto;
	const coming = auto && zkt.next_colour_step(d.colour, Date.now());
	const when = (t) => new Date(t).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" });
	const swatches = Object.entries(d.colours || {}).map(([name, hex]) =>
		`<button class="${colour.name === name ? "active" : ""}" style="background:${hex}" title="${__(name)}" data-colour="${name}"></button>`).join("");

	const device_cards = devices.length ? devices.map((x) => {
		const state = !x.enabled ? "" : x.fail_count ? "bad" : x.last_run ? "ok" : "warn";
		return `<div class="zkt-card zkt-device" data-device="${esc(x.device_id)}">
			<div class="zkt-device-top"><div><div class="zkt-device-name"><span class="zkt-dot ${state}"></span>${esc(x.device_id)}</div>
			<div class="zkt-small">${esc(x.ip || "")}:${x.port || 4370}${x.branch ? " · " + esc(x.branch) : ""}${x.model ? " · " + esc(x.model) : ""}</div></div>
			<span class="zkt-chip">${x.enabled ? esc(x.direction || "AUTO") : __("Disabled")}</span></div>
			<div class="zkt-small">${__("Last read")} ${zkt_ago(x.last_run)} · ${x.records} ${__("punches on device")}</div>
			${x.fail_count ? `<div class="zkt-small text-danger">${__("{0} failed syncs in a row", [x.fail_count])}: ${esc(x.last_status || "")}</div>` : ""}
			<div class="zkt-btn-row">
				<button class="btn btn-default btn-xs" data-act="sync">${__("Sync")}</button>
				<button class="btn btn-default btn-xs" data-act="test">${__("Test")}</button>
				<button class="btn btn-default btn-xs" data-act="users">${__("Users")}</button>
				<button class="btn btn-default btn-xs" data-act="clock">${__("Set Clock")}</button>
			</div></div>`;
	}).join("") : `<div class="zkt-empty">${__("No devices yet.")} <a href="/app/zkt-settings">${__("Add one in ZKT Settings")}</a></div>`;

	const log = (d.log || []).map((l) => `<li><time>${esc(frappe.datetime.str_to_user(l.log_time) || "")}</time>
		<span class="${l.level === "Problem" ? "text-danger" : l.level === "Warning" ? "text-warning" : ""}">${esc(l.log_entry || "")}</span></li>`).join("")
		|| `<li class="text-muted">${__("Nothing logged yet.")}</li>`;

	$root.html(`
		${warn.map((w) => `<div class="zkt-panel zkt-small" style="margin-bottom:10px"><span class="zkt-dot warn"></span>${esc(w)}</div>`).join("")}
		<div class="zkt-grid">
			${d.hrms ? kpi(__("Present Today"), d.present, __("of {0} active", [d.active]), "List/Employee Checkin") : ""}
			${d.hrms ? kpi(__("Still In"), d.still_in, __("last punch was IN"), "") : ""}
			${d.hrms ? kpi(__("Check-ins Today"), t.in + t.out + t.other, `${t.in} IN · ${t.out} OUT · ${d.from_devices} ${__("from devices")}`, "List/Employee Checkin") : ""}
			${d.hrms ? kpi(__("Employees Linked"), `${d.linked}<span class="zkt-small"> / ${d.active}</span>`, __("have a device ID"), "List/Employee") : ""}
			${kpi(__("Devices"), `${ok}<span class="zkt-small"> / ${enabled.length}</span>`, __("answering"), "Form/ZKT Settings")}
			${kpi(__("Automatic Sync"), d.auto_sync ? __("On") : __("Off"), d.auto_sync ? __("every {0} min · last {1}", [d.interval, zkt_ago(d.last_auto_sync)]) : __("turn on in ZKT Settings"), "Form/ZKT Settings")}
		</div>
		<div class="zkt-grid wide">
			${d.hrms ? `<div class="zkt-card"><h6>${__("Last 7 Days")}<span class="zkt-small">${__("IN / OUT")}</span></h6><div class="zkt-bars">${bars}</div></div>` : ""}
			<div class="zkt-card zkt-sync-card"><h6>${__("Sync")}<a class="zkt-small" href="/app/zkt-attendance-log">${__("Log")}</a></h6>
				<div class="zkt-sync-body">${sync_body}</div>
				<div class="zkt-btn-row" style="margin-top:10px"><button class="btn btn-primary btn-xs" data-hub="sync">${__("Sync All Now")}</button>
				<button class="btn btn-default btn-xs" data-hub="settings">${__("Settings")}</button></div></div>
			<div class="zkt-card"><h6>${__("Desk Colour")}<span class="zkt-chip">${!d.colour_on ? __("Off") : auto ? __("Automatic") : __("On")}</span></h6>
				${d.colour_on ? `<div class="zkt-now"><i style="background:${esc(colour.hex || "")}"></i><div><b>${esc(__(colour.name || ""))}</b>
					<div class="zkt-small">${auto ? `${esc(colour.why || "")}${coming ? ` · ${__("next")}: <span class="zkt-dot" style="background:${esc(coming.hex)}"></span>${esc(__(coming.name))}, ${esc(when(coming.t))}` : ""}` : __("Same colour until you change it")}</div></div></div>`
					: `<div class="zkt-small">${__("Mark a test system, or give every day its own colour.")}</div>`}
				${d.is_admin ? `<div class="zkt-mini-swatches">${swatches}</div>
				<div class="zkt-btn-row" style="margin-top:10px"><button class="btn btn-default btn-xs" data-hub="colour-auto">${auto ? __("Stop Changing") : __("Change Daily")}</button>
				${auto && colour.rotates ? `<button class="btn btn-default btn-xs" data-hub="colour-next">${__("Next Colour")}</button>` : ""}
				<button class="btn btn-default btn-xs" data-hub="colour-toggle">${d.colour_on ? __("Turn Off") : __("Turn On")}</button>
				<button class="btn btn-default btn-xs" data-hub="colour">${__("More Options")}</button></div>` : ""}</div>
			${d.is_admin ? `<div class="zkt-card"><h6>${__("Roles")}<span class="zkt-small">${d.roles} ${__("roles")} · ${d.custom_roles} ${__("custom")}</span></h6>
				<div class="zkt-small">${__("Copy a role with all its permissions under a new name, or see how two roles differ.")}</div>
				<div class="zkt-btn-row" style="margin-top:10px"><button class="btn btn-default btn-xs" data-hub="dup">${__("Duplicate Role")}</button>
				<button class="btn btn-default btn-xs" data-hub="cmp">${__("Compare Roles")}</button>
				<button class="btn btn-default btn-xs" data-hub="perm">${__("Role Permissions")}</button></div></div>` : ""}
		</div>
		<div class="zkt-section-title">${__("Devices")}<a class="zkt-small" href="/app/zkt-settings">${__("Manage")}</a></div>
		<div class="zkt-grid wide">${device_cards}</div>
		<div class="zkt-section-title">${__("Recent Activity")}</div>
		<div class="zkt-card"><ul class="zkt-log">${log}</ul></div>`);

	const reload = () => zkt_hub_load(wrapper);
	$root.find("[data-route]").on("click", function () {
		const route = $(this).attr("data-route");
		if (route) frappe.set_route(route.split("/"));
	});
	$root.find(".zkt-device [data-act]").on("click", function () {
		const id = $(this).closest(".zkt-device").attr("data-device"), act = $(this).attr("data-act");
		if (act === "sync") zkt.device.sync(id, reload);
		if (act === "test") zkt.device.test(id, reload);
		if (act === "users") zkt.device.users(id);
		if (act === "clock") zkt.device.simple(id, "set_device_time", __("Clock set to server time."), reload);
	});
	$root.find(".zkt-mini-swatches button").on("click", function () {
		frappe.call("zkt_integration.site_colour.set_colour", { colour: $(this).attr("data-colour"), enabled: 1 }).then((r) => {
			zkt.apply_colour(r.message);
			reload();
		});
	});
	const hub = {
		sync: () => zkt.device.sync(null, reload),
		settings: () => frappe.set_route("Form", "ZKT Settings"),
		colour: () => frappe.set_route("Form", "Site Colour Settings"),
		"colour-toggle": () => frappe.call("zkt_integration.site_colour.set_colour", { enabled: d.colour_on ? 0 : 1 }).then((r) => {
			zkt.apply_colour(d.colour_on ? null : r.message);
			reload();
		}),
		"colour-auto": () => frappe.call("zkt_integration.site_colour.set_colour", { auto: auto ? 0 : 1 }).then((r) => {
			zkt.apply_colour(r.message);
			reload();
		}),
		"colour-next": () => frappe.call("zkt_integration.site_colour.next_colour").then((r) => {
			zkt.apply_colour(r.message);
			reload();
		}),
		dup: () => zkt.duplicate_role("", reload),
		cmp: () => zkt.compare_roles(""),
		perm: () => frappe.set_route("permission-manager"),
	};
	$root.find("[data-hub]").on("click", function () {
		hub[$(this).attr("data-hub")]();
	});
}
