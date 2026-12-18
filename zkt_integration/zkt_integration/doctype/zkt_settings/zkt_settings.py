import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

DEFAULT_PORT = 4370
EMPLOYEE_FIELDS = ("Attendance Device ID", "Employee ID", "Employee Number")


class ZKTSettings(Document):
	def validate(self):
		seen_names, seen_places = set(), {}
		for row in self.get("devices") or []:
			row.device_id = (row.device_id or "").strip()
			row.ip = (row.ip or "").strip()
			if row.device_id in seen_names:
				frappe.throw(_("Row {0}: the device name {1} is already used. Give each device its own name.").format(row.idx, frappe.bold(row.device_id)))
			seen_names.add(row.device_id)
			if not 0 < cint(row.port or DEFAULT_PORT) < 65536:
				frappe.throw(_("Row {0}: the port must be between 1 and 65535.").format(row.idx))
			if row.ip:
				# two real machines on one public address are told apart by port
				place = (row.ip, cint(row.port) or DEFAULT_PORT)
				if place in seen_places:
					frappe.throw(
						_("Row {0}: {1} already uses {2} port {3}. Give this device its own address or port.").format(
							row.idx, frappe.bold(seen_places[place]), frappe.bold(place[0]), place[1]
						)
					)
				seen_places[place] = row.device_id
			if cint(row.pull_frequency) < 0:
				row.pull_frequency = 0

		if self.employee_field not in EMPLOYEE_FIELDS:
			self.employee_field = {"name": "Employee ID", "employee_number": "Employee Number"}.get(self.employee_field, "Attendance Device ID")
		if cint(self.connection_timeout) < 2:
			self.connection_timeout = 10
		if cint(self.open_shift_limit) < 1:
			self.open_shift_limit = 14
		if cint(self.repeat_window) < 0:
			self.repeat_window = 0
		if cint(self.active_hours) and not (self.sync_from and self.sync_to):
			frappe.throw(_("Set both From and To for the sync hours, or turn the option off."))

		names = {d.device_id for d in self.get("devices") or []}
		hr_app = frappe.db.exists("DocType", "Shift Type")
		for row in self.get("shift_map") or []:
			if hr_app and not frappe.db.exists("Shift Type", row.shift_type):
				frappe.throw(_("Shift row {0}: there is no Shift Type called {1}.").format(row.idx, frappe.bold(row.shift_type)))
			unknown = [n.strip() for n in (row.devices or "").split(",") if n.strip() and n.strip() not in names]
			if unknown:
				frappe.throw(_("Shift row {0}: no device called {1}.").format(row.idx, ", ".join(unknown)))
