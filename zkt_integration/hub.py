"""Data for the ZKT Hub page, in one call."""

import frappe
from frappe.utils import add_days, cint, getdate, nowdate

from . import site_colour
from .journal import current_status
from .collector import employee_field
from .sync import SETTINGS, hrms_ready


def has_app_permission():
	roles = set(frappe.get_roles())
	return bool(roles & {"System Manager", "HR Manager"})


def _pyzk_ready():
	try:
		import zk  # noqa: F401

		return True
	except ImportError:
		return False


@frappe.whitelist()
def data():
	if not has_app_permission():
		frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
	s = frappe.get_doc(SETTINGS)
	devices = [
		{
			"device_id": d.device_id,
			"ip": d.ip,
			"port": d.port,
			"enabled": cint(d.enabled),
			"branch": d.branch,
			"direction": d.punch_direction,
			"last_run": d.last_run,
			"last_status": d.last_status,
			"fail_count": cint(d.fail_count),
			"records": cint(d.last_record_count),
			"model": d.device_model,
		}
		for d in s.get("devices") or []
	]
	out = {
		"hrms": hrms_ready(),
		"pyzk": _pyzk_ready(),
		"status": current_status(),
		"auto_sync": cint(s.auto_sync),
		"interval": cint(s.sync_interval) or 15,
		"last_auto_sync": s.last_auto_sync,
		"devices": devices,
		"is_admin": "System Manager" in frappe.get_roles(),
		"colour": site_colour.config(force=True),
		"colour_on": cint(frappe.db.get_single_value("Site Colour Settings", "enabled")),
		"colours": site_colour.COLOURS,
		"log": frappe.get_all(
			"ZKT Attendance Log", fields=["log_time", "level", "device", "log_entry"], order_by="log_time desc, creation desc", limit=8
		),
		"roles": frappe.db.count("Role", {"disabled": 0}),
		"custom_roles": frappe.db.count("Role", {"disabled": 0, "is_custom": 1}),
	}
	if out["hrms"]:
		out.update(_attendance(s, [d["device_id"] for d in devices]))
	return out


def _attendance(s, device_names):
	today = getdate(nowdate())
	start = add_days(today, -6)
	field = employee_field(s.employee_field)
	rows = frappe.db.sql(
		"""select date(time) as day, log_type, count(*) as n, count(distinct employee) as people
		from `tabEmployee Checkin` where time >= %s group by date(time), log_type""",
		(start,),
		as_dict=True,
	)
	days = {}
	for r in rows:
		d = days.setdefault(str(r.day), {"in": 0, "out": 0, "other": 0})
		d[{"IN": "in", "OUT": "out"}.get(r.log_type, "other")] += cint(r.n)
	week = [{"day": str(add_days(start, i)), **days.get(str(add_days(start, i)), {"in": 0, "out": 0, "other": 0})} for i in range(7)]
	present = frappe.db.sql("select count(distinct employee) from `tabEmployee Checkin` where date(time)=%s", (today,))[0][0]
	active = frappe.db.count("Employee", {"status": "Active"})
	linked = frappe.db.count("Employee", {"status": "Active", field: ["is", "set"]}) if field != "name" else active
	open_in = frappe.db.sql(
		"""select count(*) from (select employee, max(time) t from `tabEmployee Checkin` where date(time)=%s group by employee) x
		join `tabEmployee Checkin` c on c.employee=x.employee and c.time=x.t where c.log_type='IN'""",
		(today,),
	)[0][0]
	return {
		"week": week,
		"today": week[-1],
		"present": cint(present),
		"still_in": cint(open_in),
		"active": cint(active),
		"linked": cint(linked),
		"from_devices": frappe.db.count("Employee Checkin", {"device_id": ["in", device_names or ["-"]], "time": [">=", today]}),
	}
