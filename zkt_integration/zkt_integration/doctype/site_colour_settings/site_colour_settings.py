import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate, nowdate

from zkt_integration.auto_colour import CLOCK, OWN_SET, ROTATE, as_date, parse_own


class SiteColourSettings(Document):
	def onload(self):
		"""Settings this site never stored would show empty or unticked here, and saving the
		form would then store that. So they get their defaults before the form is shown."""
		from zkt_integration.install import missing_defaults

		for field, default in missing_defaults().items():
			self.set(field, cint(default) if self.meta.get_field(field).fieldtype in ("Check", "Int") else default)

	def validate(self):
		self.check_lock()
		if self.colour == "Custom" and not re.fullmatch(r"#(?:[0-9a-fA-F]{3}){1,2}", self.custom_colour or ""):
			frappe.throw(_("Pick a custom colour, or choose one of the ready colours."))
		if (self.when_to_apply or "").endswith("contains") and not (self.url_match or "").strip():
			frappe.throw(_("Enter the text to look for in the site address."))
		self.header_gap = min(40, max(0, cint(self.header_gap)))
		self.check_widths()
		if self.apply_to == "Choose Parts" and not any(
			cint(self.get(f"tint_{p}")) for p in ("sidebar", "header", "page", "cards", "controls", "dialogs")
		):
			frappe.throw(_("Choose at least one part of the screen to colour."))
		if cint(self.show_notice) and self.notice_from and self.notice_to and self.notice_to < self.notice_from:
			frappe.throw(_("The notice ends before it starts."))
		if self.active_from and self.active_to and getdate(self.active_to) < getdate(self.active_from):
			frappe.throw(_("The last day is before the first."))
		link = (self.notice_link or "").strip()
		if link and not (link.startswith("/") and not link.startswith("//") or link.lower().startswith(("http://", "https://"))):
			frappe.throw(_("The notice link must start with / (a page of this site) or https://"))
		self.make_logo_public()
		if cint(self.sidebar_enabled):
			self.sidebar_width = min(320, max(200, cint(self.sidebar_width) or 224))
		if cint(self.auto_enabled):
			self.validate_automatic()

	def make_logo_public(self):
		"""Everyone sees the sidebar logo, so it cannot be a private file."""
		url = self.sidebar_logo or ""
		if not url.startswith("/private/files/"):
			return
		name = frappe.db.get_value("File", {"file_url": url}, "name")
		if name:
			file = frappe.get_doc("File", name)
			file.is_private = 0
			file.save(ignore_permissions=True)
			self.sidebar_logo = file.file_url

	def check_lock(self):
		from zkt_integration.desk_options import is_admin

		if not is_admin() and cint(frappe.db.get_single_value("Site Colour Settings", "lock_settings")):
			frappe.throw(_("Only the Administrator can change these settings."), frappe.PermissionError)

	def check_widths(self):
		self.table_min_width = min(300, max(40, cint(self.table_min_width) or 60))
		self.table_max_width = min(1200, max(self.table_min_width, cint(self.table_max_width) or 600))
		self.table_default_width = min(
			self.table_max_width, max(self.table_min_width, cint(self.table_default_width) or 140)
		)
		self.list_columns = min(30, max(0, cint(self.list_columns)))

	def validate_automatic(self):
		self.auto_mode = self.auto_mode or ROTATE
		if self.auto_mode == ROTATE:
			self.rotation_start = self.rotation_start or nowdate()
			if self.colour_set == OWN_SET:
				good, bad = parse_own(self.own_colours)
				if bad:
					frappe.throw(_("Not a colour name or hex code: {0}").format(", ".join(bad)))
				if len(good) < 2:
					frappe.throw(_("Choose at least two colours to rotate through."))
				self.own_colours = ", ".join(name for name, _hex in good)
		if self.auto_mode == CLOCK and not self.get("time_slots"):
			frappe.throw(_("Add at least one row to the time slots."))
		if cint(self.auto_dark) and str(self.dark_from or "") == str(self.dark_to or ""):
			frappe.throw(_("Set different times for the start and end of the dark theme."))

		for row in [*(self.get("time_slots") or []), *(self.get("special_days") or [])]:
			if row.colour == "Custom" and not re.fullmatch(r"#(?:[0-9a-fA-F]{3}){1,2}", row.custom_colour or ""):
				frappe.throw(_("Row {0}: pick the custom colour.").format(row.idx))
		for row in self.get("special_days") or []:
			if row.to_date and not cint(row.every_year) and getdate(row.to_date) < as_date(getdate(row.from_date)):
				frappe.throw(_("Special day {0}: the last day is before the first.").format(frappe.bold(row.occasion)))

	def on_update(self):
		from zkt_integration.site_colour import clear_boot

		clear_boot()
