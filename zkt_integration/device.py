"""Talking to the machine on the wall.

Everything that speaks the ZK protocol lives here, so the rest of the app deals
in punches and users rather than sockets. pyzk is imported lazily: a site can
use the rest of the app before the package is installed.
"""

from contextlib import contextmanager
from datetime import datetime

from .punch import Punch

DEFAULT_PORT = 4370
DEFAULT_TIMEOUT = 10


class DeviceUnreachable(Exception):
	"""The machine did not answer. Carries a sentence fit to show someone."""

	def __init__(self, device_name, address, port, cause):
		self.device_name = device_name
		super().__init__(f"Could not reach {device_name} at {address}:{port} - {cause}")


def zk_class():
	try:
		from zk import ZK
	except ImportError as missing:
		raise DeviceUnreachable(
			"device", "-", "-", "the Python package 'pyzk' is not installed on this server"
		) from missing
	return ZK


def device_port(device):
	return int(device.get("port") or DEFAULT_PORT)


def communication_key(device, on_warning=None):
	"""The numeric key pyzk wants. Empty means 0; letters are a mistake to report."""
	try:
		stored = device.get_password("device_password", raise_exception=False)
	except Exception:
		stored = None
	if not stored:
		return 0
	try:
		return int(stored)
	except (TypeError, ValueError):
		if on_warning:
			on_warning(f"{device.device_id}: the Device Password is not a number, so it was ignored.")
		return 0


@contextmanager
def connected(device, timeout=DEFAULT_TIMEOUT, on_warning=None):
	"""Open a session to one machine and always close it.

	ommit_ping: pyzk otherwise shells out to `ping`, which fails wherever ICMP
	is filtered even when the TCP port answers.
	"""
	port = device_port(device)
	machine = zk_class()(
		(device.ip or "").strip(),
		port=port,
		password=communication_key(device, on_warning),
		timeout=int(timeout or DEFAULT_TIMEOUT),
		force_udp=bool(int(device.get("force_udp") or 0)),
		ommit_ping=True,
	)
	session = None
	try:
		try:
			session = machine.connect()
		except Exception as cause:
			raise DeviceUnreachable(device.device_id, device.ip, port, cause) from cause
		yield session
	finally:
		if session:
			for hang_up in (session.enable_device, session.disconnect):
				try:
					hang_up()
				except Exception:
					pass


def read_punches(device, timeout=DEFAULT_TIMEOUT, lock=True, set_clock=False, on_warning=None):
	"""Every punch the machine holds, oldest first.

	The device is locked during the read so nobody can punch halfway through.
	"""
	offset = int(device.get("clock_offset") or 0)
	with connected(device, timeout, on_warning) as session:
		if lock:
			try:
				session.disable_device()
			except Exception:
				pass  # older firmware refuses; the read still works
		records = session.get_attendance() or []
		if set_clock:
			try:
				session.set_time(datetime.now())
			except Exception as trouble:
				if on_warning:
					on_warning(f"{device.device_id}: the clock could not be set - {trouble}")

	punches = [Punch.from_device_record(record.__dict__, offset) for record in records]
	punches.sort(key=lambda p: p.at)
	return punches


def _safe(call, default=None):
	try:
		value = call()
		return default if value is None else value
	except Exception:
		return default


def describe(device, timeout=DEFAULT_TIMEOUT):
	"""What the machine says about itself: model, serial, clock and capacity."""
	with connected(device, timeout) as session:
		_safe(session.read_sizes)
		clock = _safe(session.get_time)
		info = {
			"name": _safe(session.get_device_name, ""),
			"serial": _safe(session.get_serialnumber, ""),
			"platform": _safe(session.get_platform, ""),
			"firmware": _safe(session.get_firmware_version, ""),
			"mac": _safe(session.get_mac, ""),
			"device_time": clock.strftime("%Y-%m-%d %H:%M:%S") if clock else "",
			"drift_seconds": round((clock - datetime.now()).total_seconds()) if clock else None,
			"users": getattr(session, "users", 0),
			"fingers": getattr(session, "fingers", 0),
			"records": getattr(session, "records", 0),
			"users_cap": getattr(session, "users_cap", 0),
			"records_cap": getattr(session, "rec_cap", 0),
		}
	return info


def list_users(device, timeout=DEFAULT_TIMEOUT):
	with connected(device, timeout) as session:
		users = session.get_users() or []
	return [
		{
			"uid": u.uid,
			"user_id": str(u.user_id).strip(),
			"name": (u.name or "").strip(),
			"privilege": "Admin" if u.privilege == 14 else "User",
			"card": u.card or "",
		}
		for u in users
	]


def add_users(device, people, timeout=DEFAULT_TIMEOUT):
	"""Create users on the machine. `people` = [{"user_id", "name"}].

	Existing user IDs are left untouched; new ones get the next free uid.
	"""
	added, skipped, failed = [], [], []
	with connected(device, timeout) as session:
		session.disable_device()
		existing = session.get_users() or []
		taken_ids = {str(u.user_id).strip() for u in existing}
		next_uid = max([u.uid for u in existing] or [0]) + 1
		for person in people:
			user_id = str(person.get("user_id") or "").strip()
			if not user_id or user_id in taken_ids:
				skipped.append(user_id)
				continue
			try:
				session.set_user(uid=next_uid, name=(person.get("name") or "")[:24], privilege=0, user_id=user_id)
			except Exception as trouble:
				failed.append(f"{user_id}: {trouble}")
				continue
			taken_ids.add(user_id)
			added.append(user_id)
			next_uid += 1
	return {"added": added, "skipped": skipped, "failed": failed}


def set_clock(device, timeout=DEFAULT_TIMEOUT):
	with connected(device, timeout) as session:
		session.set_time(datetime.now())


def restart(device, timeout=DEFAULT_TIMEOUT):
	with connected(device, timeout) as session:
		session.restart()


def erase_punches(device, timeout=DEFAULT_TIMEOUT):
	"""Wipe the machine's own attendance memory. Irreversible, never automatic."""
	with connected(device, timeout) as session:
		session.clear_attendance()
