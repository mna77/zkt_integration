const ZKT = "zkt_integration.sync.";
const ZKT_EVENT = "zkt_sync_progress";

frappe.ui.form.on("ZKT Settings", {
	onload(frm) {
		if (!frm.zkt_listening) {
			frm.zkt_listening = true;
			frappe.realtime.on(ZKT_EVENT, (s) => zkt_draw(frm, s));
		}
	},
	refresh(frm) {
		// not a Link field: the form has to open on a site without the HR app too
		if (frappe.model.can_read("Shift Type")) {
			frappe.db.get_list("Shift Type", { pluck: "name", limit: 500 }).then((names) =>
				frm.fields_dict.shift_map.grid.update_docfield_property("shift_type", "options", names)
			);
		}
		frm.add_custom_button(__("Sync Now"), () => zkt_sync(frm)).addClass("btn-primary");
		const tools = __("Device");
		const reload = () => frm.reload_doc();
		[
			[__("Test Connection"), (id) => zkt.device.test(id, reload)],
			[__("Device Users"), (id) => zkt.device.users(id)],
			[__("Add Employees to Device"), (id) => zkt.device.push(id)],
			[__("Set Device Clock"), (id) => zkt.device.simple(id, "set_device_time", __("Clock set to server time."), reload)],
			[__("Sync This Device"), (id) => zkt_sync(frm, id)],
			[__("Restart Device"), (id) => frappe.confirm(__("Restart {0}?", [id]), () => zkt.device.simple(id, "restart_device", __("Restarting."), reload))],
			[__("Clear Device Memory"), (id) => zkt.device.erase(id)],
		].forEach(([label, fn]) => frm.add_custom_button(label, () => zkt_pick(frm, label, fn), tools));
		frm.add_custom_button(__("Activity Log"), () => frappe.set_route("List", "ZKT Attendance Log"), __("View"));
		frm.add_custom_button(__("Check-ins"), () => frappe.set_route("List", "Employee Checkin"), __("View"));
		frm.add_custom_button(__("Punch Report"), () => frappe.set_route("query-report", "ZKT Punch Report"), __("View"));
		frm.add_custom_button(__("ZKT Hub"), () => frappe.set_route("zkt-hub"), __("View"));

		if (!(frm.doc.devices || []).length) {
			frm.set_intro(__("Add your first device below: a name and its IP address. Save, then press Sync Now."), "blue");
		} else {
			frm.set_intro("");
		}
		frappe.call(ZKT + "sync_status").then((r) => zkt_draw(frm, r.message || {}));
	},
});

frappe.ui.form.on("ZKT Device", {
	ip(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.ip && !row.device_id) frappe.model.set_value(cdt, cdn, "device_id", `device-${row.idx}`);
	},
});

function zkt_devices(frm) {
	return (frm.doc.devices || []).filter((d) => d.device_id).map((d) => d.device_id);
}

function zkt_pick(frm, title, fn) {
	if (frm.is_dirty()) return frappe.msgprint(__("Save your changes first."));
	const names = zkt_devices(frm);
	if (!names.length) return frappe.msgprint(__("Add a device first."));
	if (names.length === 1) return fn(names[0]);
	frappe.prompt(
		[{ fieldname: "device", fieldtype: "Select", label: __("Device"), options: names.join("\n"), default: names[0], reqd: 1 }],
		(v) => fn(v.device),
		title,
		__("Continue")
	);
}

function zkt_sync(frm, device_id) {
	if (frm.is_dirty()) return frappe.msgprint(__("Save your changes first, then sync."));
	zkt_draw(frm, { state: "running", percent: 1, description: __("Starting...") });
	frappe.call({
		method: ZKT + "collect_now",
		args: { force: 1, device_id: device_id || null },
		callback: () => frm.reload_doc(),
		error: () => frappe.call(ZKT + "sync_status").then((r) => zkt_draw(frm, r.message || {})),
	});
}

function zkt_draw(frm, s) {
	const $w = frm.fields_dict.status_html && frm.fields_dict.status_html.$wrapper;
	if (!$w) return;
	clearTimeout(frm.zkt_poll);
	const esc = frappe.utils.escape_html;
	const devices = frm.doc.devices || [];
	const ok = devices.filter((d) => d.enabled && !d.fail_count && d.last_run).length;
	const bad = devices.filter((d) => d.enabled && d.fail_count).length;
	let head, body = "";
	if (s.state === "running") {
		head = `<span class="zkt-dot warn"></span>${__("Sync in progress")}`;
		body = `<div class="zkt-progress"><span style="width:${s.percent || 1}%"></span></div><div class="zkt-panel-sub">${esc(s.description || "")}</div>`;
		frm.zkt_poll = setTimeout(() => frappe.call(ZKT + "sync_status").then((r) => zkt_draw(frm, r.message || {})), 3000);
	} else if (s.state) {
		const trouble = (s.lines || []).some((l) => /^\[(PROBLEM|WARNING)\]/.test(l));
		const tone = s.state === "failed" ? "bad" : trouble ? "warn" : "ok";
		const title = s.state === "failed" ? __("Last sync could not finish") : trouble ? __("Last sync finished with warnings") : __("Last sync finished");
		const t = s.totals || {};
		head = `<span class="zkt-dot ${tone}"></span>${title}`;
		body = `<div class="zkt-chips">
			<span class="zkt-chip">${esc(s.finished || "")}</span>
			${s.took_seconds != null ? `<span class="zkt-chip">${s.took_seconds} s</span>` : ""}
			${t.added != null ? `<span class="zkt-chip"><b>${t.added}</b> ${__("added")}</span><span class="zkt-chip"><b>${t.in || 0}</b> IN</span><span class="zkt-chip"><b>${t.out || 0}</b> OUT</span>` : ""}
			<span class="zkt-chip">${s.trigger === "schedule" ? __("automatic") : __("manual")}</span></div>
			<ul class="zkt-lines">${(s.lines || []).map((l) => `<li class="${/^\[PROBLEM/.test(l) ? "bad" : /^\[WARNING/.test(l) ? "warn" : ""}">${esc(l)}</li>`).join("")}</ul>
			${s.error ? `<div class="text-danger small">${esc(s.error)}</div>` : ""}`;
	} else {
		head = `<span class="zkt-dot"></span>${__("No sync has run yet")}`;
	}
	$w.html(`<div class="zkt-panel">
		<div class="zkt-panel-head"><div class="zkt-panel-title">${head}</div>
		<div class="zkt-chips" style="margin:0">
			<span class="zkt-chip"><b>${devices.length}</b> ${__("devices")}</span>
			<span class="zkt-chip"><span class="zkt-dot ok"></span>${ok} ${__("OK")}</span>
			${bad ? `<span class="zkt-chip"><span class="zkt-dot bad"></span>${bad} ${__("failing")}</span>` : ""}
			<span class="zkt-chip">${frm.doc.auto_sync ? __("Auto every {0} min", [frm.doc.sync_interval || 15]) : __("Auto sync off")}</span>
		</div></div>${body}</div>`);
}

