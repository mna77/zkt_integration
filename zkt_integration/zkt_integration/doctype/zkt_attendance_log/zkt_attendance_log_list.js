frappe.listview_settings["ZKT Attendance Log"] = {
	add_fields: ["level", "device"],
	get_indicator(doc) {
		const map = { Info: "gray", Warning: "orange", Problem: "red", Refused: "yellow" };
		return [__(doc.level || "Info"), map[doc.level] || "gray", `level,=,${doc.level || "Info"}`];
	},
	onload(listview) {
		if (!frappe.user.has_role("System Manager")) return;
		listview.page.add_inner_button(__("Clear Log"), () => {
			frappe.prompt(
				[{ fieldname: "keep", fieldtype: "Select", label: __("Delete"), options: [
					{ value: "0", label: __("Everything") },
					{ value: "7", label: __("Older than 7 days") },
					{ value: "30", label: __("Older than 30 days") },
				], default: "7" }],
				(v) => frappe.call({ method: "zkt_integration.sync.clear_log", args: { older_than_days: v.keep }, freeze: true }).then((r) => {
					frappe.show_alert({ message: __("{0} entries deleted.", [(r.message || {}).deleted || 0]), indicator: "green" });
					listview.refresh();
				}),
				__("Clear Log"),
				__("Delete")
			);
		});
		listview.page.add_inner_button(__("ZKT Settings"), () => frappe.set_route("Form", "ZKT Settings"));
	},
};
