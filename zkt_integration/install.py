"""Install, migrate and the one-time copy from the apps this one replaces.

The older apps' table and app names appear in this file only, because the
copy has to read their tables.
"""

import json
import re

import frappe
from frappe.utils import cint

OLD_APP = "nexus_zkt_integration"
OLD_SETTINGS = "Nexus ZKT Settings"
OLD_DEVICE = "Nexus ZKT Device"
COPIED_FLAG = "zkt_integration_copied_old_app"

SETTINGS_DEFAULTS = {
	"auto_sync": 1,
	"sync_interval": "15",
	"employee_field": "Attendance Device ID",
	"only_active": 1,
	"skip_future_punches": 1,
	"lock_while_reading": 1,
	"connection_timeout": 10,
	"repeat_window": 2,
	"open_shift_limit": 14,
	"in_codes": "0, 4",
	"out_codes": "1, 5",
	"update_shift_sync": 1,
	"log_retention_days": 30,
	"alert_after_failures": 3,
	"alert_role": "System Manager",
	"sync_from": "06:00:00",
	"sync_to": "23:00:00",
}
COLOUR_DEFAULTS = {
	"enabled": 0,
	"colour": "Red",
	"intensity": "Light",
	"apply_to": "Whole Desk",
	"dark_mode": "Tint dark theme too",
	"label_text": "TEST SYSTEM",
	"label_style": "Pill",
	"when_to_apply": "Always",
	"show_to": "Everyone",
}

# Settings added after 1.0. A site that already has the document gets these
# once each; anything a person has saved is never touched.
COLOUR_ADDED = {
	"auto_mode": "Rotate Through Colours",
	"rotate_every": "Day",
	"change_at": "00:00:00",
	"colour_set": "All Colours",
	"rotation_order": "Strong Contrast Each Time",
	"dark_from": "19:00:00",
	"dark_to": "06:00:00",
	"sidebar_enabled": 1,
	"sidebar_style": "Icon Rail and Menu",
	"sidebar_start": "Open",
	"sidebar_width": 224,
	"form_sidebar_right": 1,
	"monday": "Blue",
	"tuesday": "Teal",
	"wednesday": "Emerald",
	"thursday": "Amber",
	"friday": "Violet",
	"saturday": "Slate",
	"sunday": "Stone",
	"january": "Sky",
	"february": "Blue",
	"march": "Emerald",
	"april": "Green",
	"may": "Lime",
	"june": "Yellow",
	"july": "Amber",
	"august": "Orange",
	"september": "Brown",
	"october": "Red",
	"november": "Violet",
	"december": "Indigo",
}
# new in 2.1
ADDED_3 = {
	"tint_sidebar": 1, "tint_header": 1, "tint_page": 1, "tint_cards": 1, "tint_controls": 1,
	"sidebar_spacing": "Normal", "header_gap": 4, "sidebar_icon_size": "Normal", "sidebar_font_size": "Normal",
	"sidebar_colour": "Follow the Desk Colour", "show_icons": 1, "show_section_titles": 1, "collapse_shortcut": 1,
	"show_search": 1, "show_notifications": 1, "label_position": "Top Centre", "watermark_strength": "Faint",
	"notice_kind": "Info", "notice_dismissible": 1, "hide_help": 1, "force_theme": "Let Each User Choose", "hide_menu_width": 1,
}  # fmt: skip
RENAMED_AREAS = {"Bars Only": "Sidebar and Header", "Navbar Only": "Page Header Only"}
TIME_SLOTS = (("05:00:00", "Amber"), ("11:00:00", "Sky"), ("17:00:00", "Orange"), ("20:00:00", "Indigo"))


def old_attendance_app_installed():
	return OLD_APP in frappe.get_installed_apps()


def before_install():
	frappe.clear_cache()


def after_install():
	frappe.clear_cache()
	after_migrate()
	try:
		copy_from_old_app(quiet=True)
	except frappe.DoesNotExistError:
		frappe.clear_last_message()
	print(
		"\nZKT Integration is installed.\n"
		"  1. Open ZKT Settings, add your device (name + IP address) and save.\n"
		"  2. On each Employee fill Attendance Device ID with their user number on the device.\n"
		"  3. Press Sync Now. Colours and sidebar: Site Colour Settings. Role copy: Duplicate on any Role.\n"
	)


def after_migrate():
	for doctype, defaults in (("ZKT Settings", SETTINGS_DEFAULTS), ("Site Colour Settings", COLOUR_DEFAULTS)):
		try:
			_fill_single(doctype, defaults)
		except frappe.DoesNotExistError:
			# metadata not visible yet in this process; the next migrate fills it
			frappe.clear_last_message()
	try:
		_fill_added()
		fill_missing()
	except frappe.DoesNotExistError:
		frappe.clear_last_message()
	_tidy_values()
	fit_workspace()
	wide_list_options()
	from .desk_options import install_problems, refresh_assets

	refresh_assets()
	for line in install_problems():
		print("ZKT Integration:", line)


LIST_FIELDS = "\n" + "\n".join(str(n) for n in range(4, 31))


def wide_list_options():
	"""Version 15 lets List Settings show at most 10 columns. Allow up to 30; the list
	scrolls sideways when they do not fit. Version 16 has no such limit."""
	field = frappe.get_meta("List View Settings").get_field("total_fields")
	if not field or field.fieldtype != "Select" or (field.options or "").rstrip().endswith("\n30"):
		return
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	make_property_setter(
		"List View Settings", "total_fields", "options", LIST_FIELDS, "Text", validate_fields_for_doctype=False
	)


def fit_workspace(app_name=None):
	"""Match the workspace to what is installed: one link to a missing HR form would
	stop the whole page from loading. Runs again when another app is added."""
	name = "ZKT Integration"
	if not frappe.db.exists("Workspace", name):
		return
	if frappe.db.exists("DocType", "Employee Checkin"):
		if not frappe.db.exists("Workspace Link", {"parent": name, "link_to": "Employee Checkin"}):
			frappe.reload_doc("ZKT Integration", "workspace", "zkt_integration", force=True)
		return
	doc = frappe.get_doc("Workspace", name)
	gone = {r.link_to for r in [*doc.links, *doc.shortcuts] if (r.get("link_type") or r.get("type")) == "DocType"}
	gone = {d for d in gone if d and not frappe.db.exists("DocType", d)}
	if not gone:
		return
	labels = {r.label for r in doc.shortcuts if r.link_to in gone}
	for table in ("Workspace Link", "Workspace Shortcut"):
		frappe.db.delete(table, {"parent": name, "link_to": ["in", list(gone)]})
	blocks = [b for b in json.loads(doc.content or "[]") if (b.get("data") or {}).get("shortcut_name") not in labels]
	frappe.db.set_value("Workspace", name, "content", json.dumps(blocks), update_modified=False)
	frappe.clear_document_cache("Workspace", name)


def _stored(doctype, field):
	found = frappe.db.sql("select value from `tabSingles` where doctype=%s and field=%s", (doctype, field))
	return found[0][0] if found else None


def _unset(value):
	"""Nothing chosen yet. Frappe stamps an empty Time field with the moment of
	installation, microseconds and all, which no person ever types."""
	return value in (None, "", 0) or re.fullmatch(r"\d+:\d+:\d+\.\d+", str(value))


def missing_defaults(doctype="Site Colour Settings"):
	"""{field: default} for every setting this site has never stored."""
	meta = frappe.get_meta(doctype)
	stored = set(frappe.db.sql_list("select field from `tabSingles` where doctype=%s", doctype))
	skip = ("Section Break", "Column Break", "Tab Break", "HTML", "Button", *frappe.model.table_fields)
	return {
		f.fieldname: f.default
		for f in meta.fields
		if f.fieldname not in stored and f.default is not None and f.fieldtype not in skip
	}


def fill_missing(doctype="Site Colour Settings"):
	"""Every setting this site has never stored gets the doctype's default. Runs on each
	migrate, so a field added by any update is never left reading as empty or off."""
	missing = missing_defaults(doctype)
	for field, default in missing.items():
		frappe.db.set_single_value(doctype, field, default, update_modified=False)
	if missing:
		frappe.clear_document_cache(doctype, doctype)
	return list(missing)


def _fill_added():
	"""Give settings that are new since the site's last update their defaults, once each.
	The marker lives in the document, so it goes away with it when the app is uninstalled."""
	done = cint(_stored("Site Colour Settings", "filled_version"))
	if done >= 3:
		return
	doc = frappe.get_doc("Site Colour Settings")
	if done < 2:
		doc.update(COLOUR_ADDED)  # nobody can have chosen these yet: the fields are new
		doc.set("time_slots", [{"from_time": start, "colour": colour} for start, colour in TIME_SLOTS])
	doc.update(ADDED_3)
	doc.apply_to = RENAMED_AREAS.get(doc.apply_to, doc.apply_to or "Whole Desk")
	doc.filled_version = 3
	doc.flags.ignore_mandatory = True
	doc.flags.ignore_permissions = True
	doc.save(ignore_permissions=True)

	# in 1.0 these could hold the moment of installation, which also left the form "Not Saved"
	for key in ("sync_from", "sync_to"):
		if _unset(_stored("ZKT Settings", key)):
			frappe.db.set_single_value("ZKT Settings", key, SETTINGS_DEFAULTS[key], update_modified=False)


def _tidy_values():
	raw = frappe.db.get_single_value("ZKT Settings", "employee_field")
	labels = {"attendance_device_id": "Attendance Device ID", "name": "Employee ID", "employee_number": "Employee Number"}
	if raw in labels:
		frappe.db.set_single_value("ZKT Settings", "employee_field", labels[raw], update_modified=False)


def _fill_single(doctype, defaults):
	"""Give a Single its defaults once, without overwriting what people chose."""
	if frappe.db.get_single_value(doctype, "defaults_set"):
		return
	doc = frappe.get_doc(doctype)
	for key, value in defaults.items():
		if _unset(doc.get(key)) and key != "enabled":
			doc.set(key, value)
	doc.defaults_set = 1
	doc.flags.ignore_mandatory = True
	doc.save(ignore_permissions=True)


def copy_from_old_app(quiet=False, force=False):
	"""Copy devices and shift links from the attendance app this one replaces."""
	if not force and frappe.db.get_default(COPIED_FLAG):
		return
	if not frappe.db.table_exists(OLD_DEVICE):
		frappe.db.set_default(COPIED_FLAG, "1")
		return

	from frappe.utils.password import get_decrypted_password

	settings = frappe.get_doc("ZKT Settings")
	have = {d.device_id for d in settings.get("devices") or []}
	copied = 0
	for row in frappe.db.sql(f"select * from `tab{OLD_DEVICE}` order by idx", as_dict=True):
		if not row.device_id or row.device_id in have:
			continue
		settings.append(
			"devices",
			{
				"device_id": row.device_id,
				"enabled": 1,
				"ip": row.ip,
				"port": cint(row.get("port")) or 4370,
				"device_password": get_decrypted_password(OLD_DEVICE, row.name, "device_password", raise_exception=False) or "",
				"punch_direction": row.get("punch_direction") or "AUTO",
				"pull_frequency": cint(row.get("pull_frequency")),
				"last_run": row.get("last_run"),
				"latitude": row.get("latitude") or 0,
				"longitude": row.get("longitude") or 0,
			},
		)
		copied += 1

	found = frappe.db.sql(
		"select value from `tabSingles` where doctype=%s and field='shift_type_device_mapping'", OLD_SETTINGS
	)
	raw = found[0][0] if found else None
	try:
		mapping = json.loads(raw) if isinstance(raw, str) and raw.strip() else []
	except ValueError:
		mapping = []
	mapped = {m.shift_type for m in settings.get("shift_map") or []}
	for entry in mapping if isinstance(mapping, list) else []:
		shift = entry.get("shift_type_name")
		devices = entry.get("related_device_id") or []
		if isinstance(devices, str):
			devices = [devices]
		if shift and shift not in mapped and frappe.db.exists("Shift Type", shift):
			settings.append("shift_map", {"shift_type": shift, "devices": ", ".join(devices)})

	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)
	frappe.db.set_default(COPIED_FLAG, "1")
	if not quiet or copied:
		print(f"ZKT Integration: copied {copied} device(s) from the previous attendance app.")


def before_uninstall():
	from .sync import forget_status

	forget_status()
	# List Settings goes back to at most 10 columns
	frappe.db.delete(
		"Property Setter", {"doc_type": "List View Settings", "field_name": "total_fields", "property": "options"}
	)
	for name in frappe.get_all("List View Settings", {"total_fields": (">", "10")}, pluck="name"):
		frappe.db.set_value("List View Settings", name, "total_fields", "10", update_modified=False)
	frappe.clear_cache(doctype="List View Settings")
