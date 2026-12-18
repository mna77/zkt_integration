frappe.ui.form.on("Role", {
	refresh(frm) {
		if (frm.is_new() || !frappe.user.has_role("System Manager")) return;
		frm.add_custom_button(__("Duplicate Role"), () => zkt.duplicate_role(frm.doc.name));
		frm.add_custom_button(__("Compare With..."), () => zkt.compare_roles(frm.doc.name), __("Tools"));
		frm.add_custom_button(__("Role Permissions"), () => frappe.set_route("permission-manager", { role: frm.doc.name }), __("Tools"));
	},
});
