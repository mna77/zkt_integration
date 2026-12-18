"""One run: read every machine, write what is new into Employee Checkin."""

import functools
import inspect
from dataclasses import dataclass, field
from datetime import datetime

import frappe
from frappe.utils import cint, getdate, now_datetime

from .device import DeviceUnreachable, device_port, read_punches
from .journal import Journal, RunStatus
from .punch import REPEAT, DirectionRule, Reading, Rules, Tally

CHECKIN_DOCTYPE = "Employee Checkin"
FIELD_MAP = {"Attendance Device ID": "attendance_device_id", "Employee ID": "name", "Employee Number": "employee_number"}


def employee_field(value):
	"""Setting label -> Employee fieldname (old raw fieldnames still work)."""
	return FIELD_MAP.get(value) or (value if value in FIELD_MAP.values() else "attendance_device_id")
READING_SHARE = 0.3
WRITING_SHARE = 0.65
PROGRESS_REPORTS = 25


@dataclass
class Take:
	"""What one machine handed over this run, and how its punches fared."""

	device: object
	read_at: datetime
	punches: list
	tally: Tally = field(default_factory=Tally)


@functools.lru_cache(maxsize=1)
def checkin_helper():
	"""The HRMS helper and the arguments the installed release accepts."""
	from hrms.hr.doctype.employee_checkin.employee_checkin import add_log_based_on_employee_field

	accepted = set(inspect.signature(add_log_based_on_employee_field).parameters)
	return add_log_based_on_employee_field, accepted


def device_rows(settings, only=None):
	rows = [d for d in settings.get("devices") or [] if cint(d.enabled) and (d.ip or "").strip()]
	if only:
		wanted = {only} if isinstance(only, str) else set(only)
		rows = [d for d in rows if d.device_id in wanted]
	return rows


class Collector:
	def __init__(self, settings, ignore_wait=False, live=False, only=None, trigger="manual"):
		self.settings = settings
		self.devices = device_rows(settings, only)
		self.ignore_wait = ignore_wait
		self.trigger = trigger
		self.journal = Journal(detail=cint(settings.get("detailed_log")))
		self.status = RunStatus(live=live)
		self.rules = Rules.from_settings(settings)
		self.field = employee_field(settings.get("employee_field"))
		self.timeout = cint(settings.get("connection_timeout")) or 10
		self.import_from = getdate(settings.import_from) if settings.get("import_from") else None
		self.no_future = cint(settings.get("skip_future_punches"))
		self.totals = {"read": 0, "added": 0, "in": 0, "out": 0, "devices_ok": 0, "devices_failed": 0}
		self._slice = (0.0, 100.0)

	# ------------------------------------------------------------------
	def collect(self):
		self.status.begin(self.trigger)
		try:
			read_at = self._visit_every_device()
		except Exception as trouble:
			self.status.fail(trouble, self.journal)
			raise
		if cint(self.settings.get("update_shift_sync")):
			self._advance_shift_types(read_at)
		self.status.finish(self.journal, self.totals)
		return self.report()

	def report(self):
		return {
			"lines": list(self.journal.notable),
			"totals": self.totals,
			"started": self.status.started_at.strftime("%H:%M:%S") if self.status.started_at else None,
			"finished": self.status.ended_at.strftime("%H:%M:%S") if self.status.ended_at else None,
			"took_seconds": self.status.seconds_taken,
		}

	def _visit_every_device(self):
		"""Read every machine first, then write: a day spread over several doors
		is one story, and deciding IN/OUT per machine gets half of it backwards."""
		if not self.devices:
			self.journal.problem("No enabled device with an IP address is listed in ZKT Settings.")
			return {}
		staff = self._staff()
		if not staff:
			self.journal.problem(
				f"Nothing was read: no employee has the field '{self.field}' filled. "
				"Fill it on each Employee with their user number on the machine."
			)
			return {}
		takes = self._read_every_device(staff)
		self._record(takes, staff)
		return {take.device.device_id: take.read_at for take in takes}

	def _read_every_device(self, staff):
		takes = []
		share = READING_SHARE * 100.0 / (len(self.devices) or 1)
		for position, device in enumerate(self.devices):
			self._slice = (position * share, share)
			waited = self._wait_remaining(device)
			if waited is not None:
				self.journal.write(
					f"{device.device_id} was left alone: read every {self._interval(device)} minutes, "
					f"only {waited:.0f} have passed.",
					device=device.device_id,
				)
				continue

			self._show(0.1, f"{device.device_id}: connecting to {device.ip}:{device_port(device)}")
			started = datetime.now()
			try:
				everything = read_punches(
					device,
					timeout=self.timeout,
					lock=cint(self.settings.get("lock_while_reading")),
					set_clock=cint(self.settings.get("set_device_time")),
					on_warning=lambda s, d=device.device_id: self.journal.warn(s, d),
				)
			except DeviceUnreachable as unreachable:
				self.journal.problem(str(unreachable), device.device_id)
				self._note_device(device, ok=False, status=str(unreachable)[:140])
				continue

			mine = [p for p in everything if p.user_id in staff]
			self.journal.info(
				f"{device.device_id} held {len(everything)} punches: {len(mine)} from known employees, "
				f"{len(everything) - len(mine)} from unknown users.",
				device.device_id,
			)
			self.totals["read"] += len(everything)
			self._note_device(device, ok=True, status=f"OK - {len(everything)} punches on device", when=started, count=len(everything))
			takes.append(Take(device=device, read_at=started, punches=mine))
		return takes

	def _interval(self, device):
		return cint(device.pull_frequency) or cint(self.settings.get("sync_interval")) or 15

	def _wait_remaining(self, device):
		if self.ignore_wait or not device.last_run:
			return None
		elapsed = (datetime.now() - frappe.utils.get_datetime(device.last_run)).total_seconds() / 60
		# a minute of slack so a 5-minute scheduler does not miss a 15-minute slot
		return elapsed if elapsed < self._interval(device) - 1 else None

	def _note_device(self, device, ok, status, when=None, count=None):
		values = {"last_status": status, "fail_count": 0 if ok else cint(device.fail_count) + 1}
		if ok:
			values["last_run"] = when
			values["last_record_count"] = count or 0
		for key, value in values.items():
			device.set(key, value)
		# db_set-style write: the settings document itself is not re-validated mid-run
		frappe.db.set_value("ZKT Device", device.name, values, update_modified=False)

	def _record(self, takes, staff):
		stream = sorted(
			((punch, take) for take in takes for punch in take.punches),
			key=lambda pair: (pair[0].at, pair[1].device.device_id),
		)
		if stream:
			rules = {t.device.device_id: DirectionRule(t.device.punch_direction, self.rules) for t in takes}
			known = self._already_recorded(set(staff.values()), stream[0][0].at)
			latest = {}
			every = max(1, len(stream) // PROGRESS_REPORTS)
			now = now_datetime()

			for seen, (punch, take) in enumerate(stream, start=1):
				if seen % every == 0 or seen == len(stream):
					self._show_overall(READING_SHARE + WRITING_SHARE * seen / len(stream), f"{seen} of {len(stream)} punches checked")

				if (self.import_from and punch.at.date() < self.import_from) or (self.no_future and punch.at > now):
					take.tally.skipped += 1
					continue

				employee = staff[punch.user_id]
				if (employee, punch.at) in known:
					latest[employee] = Reading(punch.at, known[(employee, punch.at)])
					take.tally.already_known += 1
					continue

				previous = latest.get(employee) or self._last_reading_before(employee, punch.at)
				direction = rules[take.device.device_id].decide(punch, previous)
				if direction == REPEAT:
					take.tally.repeats += 1
					continue

				refusal = self._store(take.device, punch, direction)
				if refusal is None:
					latest[employee] = Reading(punch.at, direction)
					known[(employee, punch.at)] = direction
					take.tally.count(direction)
				else:
					take.tally.rejected += 1
					self.journal.refusal(f"{punch.user_id} at {punch.at}: {refusal}", take.device.device_id)

		for take in takes:
			self.totals["added"] += take.tally.stored
			self.totals["in"] += take.tally.arrivals
			self.totals["out"] += take.tally.departures
			self.journal.info(take.tally.describe(take.device.device_id, len(take.punches)), take.device.device_id)
		self.totals["devices_ok"] = len(takes)
		self.totals["devices_failed"] = self.journal.problems

	# ------------------------------------------------------------------
	def _staff(self):
		"""{number on the machine: Employee}."""
		filters = {self.field: ["is", "set"]}
		if cint(self.settings.get("only_active")):
			filters["status"] = "Active"
		rows = frappe.get_all("Employee", filters=filters, fields=["name", f"{self.field} as device_user"])
		return {str(r.device_user).strip(): r.name for r in rows if r.device_user}

	def _already_recorded(self, employees, from_time):
		rows = frappe.get_all(
			CHECKIN_DOCTYPE,
			filters={"employee": ["in", sorted(employees)], "time": [">=", from_time]},
			fields=["employee", "time", "log_type"],
		)
		return {(r.employee, frappe.utils.get_datetime(r.time)): (r.log_type or "") for r in rows}

	def _last_reading_before(self, employee, moment):
		row = frappe.db.get_value(
			CHECKIN_DOCTYPE,
			{"employee": employee, "time": ["<", moment]},
			["time", "log_type"],
			order_by="time desc",
			as_dict=True,
		)
		return Reading(frappe.utils.get_datetime(row.time), row.log_type or "") if row else None

	def _store(self, device, punch, direction):
		"""Create one Employee Checkin. Returns None, or the reason it was refused."""
		helper, accepted = checkin_helper()
		arguments = {
			"employee_field_value": punch.user_id,
			"timestamp": str(punch.at),
			"device_id": device.device_id,
			"log_type": direction or None,
		}
		optional = {
			"employee_fieldname": self.field,
			"skip_auto_attendance": cint(self.settings.get("skip_auto_attendance")),
			"latitude": device.latitude or None,
			"longitude": device.longitude or None,
		}
		arguments.update({k: v for k, v in optional.items() if k in accepted})
		try:
			helper(**arguments)
			return None
		except Exception as refusal:
			frappe.clear_messages()
			return str(refusal) or refusal.__class__.__name__

	# ------------------------------------------------------------------
	def _advance_shift_types(self, read_at):
		"""Move each mapped Shift Type's Last Sync of Checkin forward, but only
		when every machine it depends on was read in this run."""
		if not frappe.db.exists("DocType", "Shift Type"):
			return
		for entry in self.settings.get("shift_map") or []:
			if not entry.shift_type:
				continue
			wanted = [n.strip() for n in (entry.devices or "").split(",") if n.strip()] or [
				d.device_id for d in device_rows(self.settings)
			]
			if not wanted or not all(name in read_at for name in wanted):
				continue
			complete_to = min(read_at[name] for name in wanted)
			frappe.db.set_value("Shift Type", entry.shift_type, "last_sync_of_checkin", complete_to)
			self.journal.info(f"{entry.shift_type} is now complete up to {complete_to:%Y-%m-%d %H:%M:%S}.")

	def _show(self, fraction, description):
		self.status.advance(self._slice[0] + self._slice[1] * fraction, description)

	def _show_overall(self, fraction, description):
		self.status.advance(fraction * 100.0, description)
