frappe.listview_settings["Role"] = Object.assign(frappe.listview_settings["Role"] || {}, {
	onload(listview) {
		if (!frappe.user.has_role("System Manager")) return;
		listview.page.add_inner_button(__("Duplicate Role"), () => {
			const picked = listview.get_checked_items(true);
			zkt.duplicate_role(picked.length === 1 ? picked[0] : "", () => listview.refresh());
		});
	},
});
