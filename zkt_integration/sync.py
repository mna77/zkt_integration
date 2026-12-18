"""Everything that can start work on a device: buttons, the scheduler, bench."""

import frappe
from frappe import _
from frappe.utils import cint, get_time, now_datetime

from . import device as zk
from .collector import Collector, device_rows, employee_field
from .journal import Journal, RunStatus, a_run_is_under_way, current_status

SETTINGS = "ZKT Settings"
JOB_ID = "zkt_integration_sync"


def settings():
	return frappe.get_doc(SETTINGS)


def hrms_ready():
	return bool(frappe.db.exists("DocType", "Employee Checkin"))


def _guard():
	frappe.only_for(("System Manager", "HR Manager"))


def _row(device_id):
	for row in settings().get("devices") or []:
		if row.device_id == device_id:
			return row
	frappe.throw(_("There is no device called {0}.").format(device_id))


def _require_hrms():
	if not hrms_ready():
		frappe.throw(_("Attendance sync needs the HR app (Employee Checkin) on this site."))


# ----------------------------------------------------------------------
# syncing
# ----------------------------------------------------------------------
@frappe.whitelist()
def collect_now(force=False, device_id=None):
	"""The Sync Now buttons. force=1 ignores each device's wait time."""
	_guard()
	_require_hrms()
	if a_run_is_under_way():
		frappe.throw(
			_("A sync is already running (started at {0}). Wait for it to finish.").format(current_status().get("started"))
		)
	run = Collector(
		settings(),
		ignore_wait=cint(force),
		live=bool(getattr(frappe.local, "request", None)),
		only=device_id or None,
		trigger="manual",
	)
	return run.collect()


def _within_active_hours(s):
	if not cint(s.get("active_hours")) or not (s.sync_from and s.sync_to):
		return True
	now, start, end = now_datetime().time(), get_time(s.sync_from), get_time(s.sync_to)
	return start <= now <= end if start <= end else (now >= start or now <= end)


def scheduled_sync():
	"""Runs every 5 minutes (hooks). Cheap check, then a job on the long queue."""
	if not hrms_ready():
		return
	s = settings()
	if not cint(s.auto_sync) or not _within_active_hours(s):
		return
	probe = Collector(s, trigger="schedule")
	if not any(probe._wait_remaining(d) is None for d in probe.devices):
		return  # nothing is due yet
	from .install import old_attendance_app_installed

	if old_attendance_app_installed():
		return  # the app this one replaces is still installed; let it finish being removed
	if a_run_is_under_way():
		return
	frappe.enqueue(
		"zkt_integration.sync.background_sync",
		queue="long",
		timeout=3600,
		job_id=JOB_ID,
		deduplicate=True,
	)


def background_sync():
	if a_run_is_under_way():
		return
	s = settings()
	result = Collector(s, ignore_wait=False, live=False, trigger="schedule").collect()
	frappe.db.set_single_value(SETTINGS, "last_auto_sync", now_datetime(), update_modified=False)
	_alert_on_failures(s)
	return result


def _alert_on_failures(s):
	"""Tell the chosen people when a device keeps failing."""
	limit = cint(s.get("alert_after_failures"))
	if not limit:
		return
	failing = [d for d in device_rows(settings()) if cint(d.fail_count) == limit]
	if not failing:
		return
	users = _alert_users(s)
	names = ", ".join(d.device_id for d in failing)
	for user in users:
		try:
			frappe.get_doc(
				{
					"doctype": "Notification Log",
					"subject": _("Biometric device not reachable: {0}").format(names),
					"email_content": _("{0} failed {1} syncs in a row. Check power and network.").format(names, limit),
					"for_user": user,
					"type": "Alert",
					"document_type": SETTINGS,
					"document_name": SETTINGS,
				}
			).insert(ignore_permissions=True)
		except Exception:
			pass


def _alert_users(s):
	role = s.get("alert_role") or "System Manager"
	users = frappe.get_all("Has Role", filters={"role": role, "parenttype": "User"}, pluck="parent")
	return [u for u in set(users) if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")]


@frappe.whitelist()
def sync_status():
	_guard()
	return current_status()


@frappe.whitelist()
def reset_status():
	"""Clear a stuck progress bar."""
	_guard()
	RunStatus.forget()
	return current_status()


@frappe.whitelist()
def clear_log(older_than_days=0):
	_guard()
	return {"deleted": Journal.clear(older_than_days)}


def purge_old_log():
	"""Daily job: keep the log to the retention set in ZKT Settings."""
	days = cint(frappe.db.get_single_value(SETTINGS, "log_retention_days"))
	if days > 0:
		Journal.clear(days)


# ----------------------------------------------------------------------
# device tools
# ----------------------------------------------------------------------
def _timeout():
	return cint(frappe.db.get_single_value(SETTINGS, "connection_timeout")) or 10


def _attempt(device_id, action, done_message, journal_line=None, notable=False):
	row = _row(device_id)
	try:
		result = action(row, _timeout())
	except zk.DeviceUnreachable as unreachable:
		frappe.throw(str(unreachable), title=_("Device not reachable"))
	except Exception as trouble:
		frappe.throw(_("{0}: {1}").format(device_id, trouble), title=_("Device error"))
	if journal_line:
		Journal().write(journal_line, notable=notable, device=device_id)
	return {"message": done_message, "result": result}


@frappe.whitelist()
def test_connection(device_id):
	_guard()
	out = _attempt(device_id, zk.describe, _("Connected"))
	info = out["result"]
	frappe.db.set_value(
		"ZKT Device",
		_row(device_id).name,
		{"serial_number": info.get("serial") or "", "device_model": info.get("platform") or info.get("name") or ""},
		update_modified=False,
	)
	return info


@frappe.whitelist()
def device_users(device_id):
	"""Users on the machine, each matched to an Employee where possible."""
	_guard()
	users = _attempt(device_id, zk.list_users, "")["result"]
	field = employee_field(frappe.db.get_single_value(SETTINGS, "employee_field"))
	matched = {}
	if frappe.db.exists("DocType", "Employee"):
		for e in frappe.get_all("Employee", filters={field: ["is", "set"]}, fields=["name", "employee_name", "status", f"{field} as device_user"]):
			matched[str(e.device_user).strip()] = e
	for u in users:
		e = matched.get(u["user_id"])
		u["employee"] = e.name if e else ""
		u["employee_name"] = e.employee_name if e else ""
		u["status"] = e.status if e else ""
	return {"users": users, "field": field}


@frappe.whitelist()
def link_employee(employee, device_user_id):
	"""Fill the employee's device ID from the Device Users dialog."""
	_guard()
	field = employee_field(frappe.db.get_single_value(SETTINGS, "employee_field"))
	if field == "name":
		frappe.throw(_("Employees are matched by their ID, so there is nothing to fill."))
	frappe.db.set_value("Employee", employee, field, str(device_user_id).strip())
	return True


@frappe.whitelist()
def push_employees(device_id, employees=None):
	"""Create users on the machine for employees that have a device ID but are not on it yet."""
	_guard()
	field = employee_field(frappe.db.get_single_value(SETTINGS, "employee_field"))
	filters = {field: ["is", "set"], "status": "Active"}
	if employees:
		filters["name"] = ["in", frappe.parse_json(employees)]
	people = [
		{"user_id": r.device_user, "name": r.employee_name}
		for r in frappe.get_all("Employee", filters=filters, fields=["employee_name", f"{field} as device_user"])
	]
	result = _attempt(
		device_id,
		lambda row, t: zk.add_users(row, people, t),
		_("Done"),
	)["result"]
	Journal().write(f"{len(result['added'])} employees were added to {device_id}.", notable=True, device=device_id)
	return result


@frappe.whitelist()
def set_device_time(device_id):
	_guard()
	return _attempt(device_id, zk.set_clock, _("Clock set"), f"The clock of {device_id} was set to server time.")


@frappe.whitelist()
def restart_device(device_id):
	_guard()
	return _attempt(device_id, zk.restart, _("Restarting"), f"{device_id} was restarted on request.")


@frappe.whitelist()
def erase_device(device_id, confirm=None):
	"""Wipe one machine's memory. The form makes the person type the name back."""
	frappe.only_for("System Manager")
	if confirm != device_id:
		frappe.throw(_("The name does not match. Nothing was erased."))
	return _attempt(device_id, zk.erase_punches, _("Erased"), f"The memory of {device_id} was erased on request.", notable=True)


def forget_status():
	RunStatus.forget()
