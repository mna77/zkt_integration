"""What a run wrote down, and how far along it is.

The permanent record lives in ZKT Attendance Log; the live progress lives in
the cache, because it is worthless an hour later.
"""

import time
from datetime import datetime

import frappe
from frappe.utils import add_days, cint, now_datetime

LOG_DOCTYPE = "ZKT Attendance Log"
PROGRESS_EVENT = "zkt_sync_progress"
STATUS_CACHE_KEY = "zkt_integration_sync_status"

SILENCE_MEANS_DEAD = 180  # seconds without progress before a run is called dead
STATUS_KEEPS_FOR = 7 * 24 * 3600

IDLE, RUNNING, FINISHED, BROKEN = "idle", "running", "done", "failed"


class Journal:
	"""The written record of one run.

	Lines marked `notable` are also handed back to whoever pressed the button.
	`detail=False` (from settings) keeps routine lines out of the table.
	"""

	def __init__(self, detail=True):
		self.notable = []
		self.detail = detail
		self.problems = 0

	def write(self, sentence, notable=False, level="Info", device=None):
		if notable:
			self.notable.append(sentence)
		if not (notable or self.detail or level != "Info"):
			return
		try:
			frappe.get_doc(
				{
					"doctype": LOG_DOCTYPE,
					"log_entry": sentence,
					"log_time": now_datetime(),
					"level": level,
					"device": device,
				}
			).insert(ignore_permissions=True)
		except Exception:
			pass  # the log must never break a sync

	def info(self, sentence, device=None):
		self.write(sentence, notable=True, device=device)

	def warn(self, sentence, device=None):
		self.write(f"[WARNING] {sentence}", notable=True, level="Warning", device=device)

	def problem(self, sentence, device=None):
		self.problems += 1
		self.write(f"[PROBLEM] {sentence}", notable=True, level="Problem", device=device)

	def refusal(self, sentence, device=None):
		self.write(f"[REFUSED] {sentence}", level="Refused", device=device)

	@staticmethod
	def clear(older_than_days=0):
		"""Delete log lines; all of them, or only those older than N days."""
		filters = {}
		if cint(older_than_days) > 0:
			filters["log_time"] = ["<", add_days(now_datetime(), -cint(older_than_days))]
		count = frappe.db.count(LOG_DOCTYPE, filters)
		if count:
			frappe.db.delete(LOG_DOCTYPE, filters)
		return count


class RunStatus:
	"""How far along the current run is, readable after a page refresh."""

	def __init__(self, live=False):
		self.live = live
		self.started_at = None
		self.ended_at = None

	def begin(self, trigger="manual"):
		self.started_at = datetime.now()
		self._store(
			state=RUNNING,
			percent=1,
			description="Starting...",
			started=self.started_at.strftime("%Y-%m-%d %H:%M:%S"),
			finished=None,
			took_seconds=None,
			error=None,
			trigger=trigger,
			lines=[],
		)

	def advance(self, percent, description):
		self._store(state=RUNNING, percent=max(1, min(99, int(percent))), description=description)

	def finish(self, journal, totals=None):
		self.ended_at = datetime.now()
		self._store(
			state=FINISHED,
			percent=100,
			description="Finished",
			finished=self.ended_at.strftime("%Y-%m-%d %H:%M:%S"),
			took_seconds=self.seconds_taken,
			lines=list(journal.notable),
			totals=totals or {},
		)

	def fail(self, error, journal):
		self.ended_at = datetime.now()
		self._store(
			state=BROKEN,
			percent=100,
			description=str(error)[:200],
			error=str(error)[:500],
			finished=self.ended_at.strftime("%Y-%m-%d %H:%M:%S"),
			took_seconds=self.seconds_taken,
			lines=list(journal.notable),
		)

	@property
	def seconds_taken(self):
		if not (self.started_at and self.ended_at):
			return None
		return round((self.ended_at - self.started_at).total_seconds(), 1)

	def _store(self, **fields):
		"""Neither the cache nor the socket may break a sync."""
		try:
			snapshot = dict(read_status() or {})
			snapshot.update(fields)
			snapshot["updated_ts"] = time.time()
			frappe.cache.set_value(STATUS_CACHE_KEY, snapshot, expires_in_sec=STATUS_KEEPS_FOR)
			if self.live:
				frappe.publish_realtime(PROGRESS_EVENT, dict(snapshot), user=frappe.session.user)
		except Exception:
			pass

	@staticmethod
	def forget():
		try:
			frappe.cache.delete_value(STATUS_CACHE_KEY)
		except Exception:
			pass


def read_status():
	# expires=True: on v15 a key written with an expiry is never put in the
	# request-local cache, while a miss on a plain read is - and would stick.
	return frappe.cache.get_value(STATUS_CACHE_KEY, expires=True)


def current_status():
	"""What the form should draw. A run silent for 3 minutes is reported dead."""
	snapshot = read_status() or {}
	if snapshot.get("state") != RUNNING:
		return snapshot
	if time.time() - (snapshot.get("updated_ts") or 0) <= SILENCE_MEANS_DEAD:
		return snapshot
	snapshot["state"] = BROKEN
	snapshot["error"] = snapshot["description"] = "The sync stopped without finishing (no progress for 3 minutes)."
	try:
		frappe.cache.set_value(STATUS_CACHE_KEY, snapshot, expires_in_sec=STATUS_KEEPS_FOR)
	except Exception:
		pass
	return snapshot


def a_run_is_under_way():
	return current_status().get("state") == RUNNING
