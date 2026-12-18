"""Self-checks: bench --site <site> execute zkt_integration.checks.run

Uses a simulated ZKTeco device, so no hardware is needed. Everything the
checks create is rolled back at the end.
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

import frappe
from frappe.utils import add_days, nowdate

from . import device as zk_device
from .punch import ARRIVAL, DEPARTURE, REPEAT, DirectionRule, Punch, Reading, Rules

RESULTS = []


def ok(name, condition, detail=""):
	RESULTS.append((bool(condition), name, detail))


# ---------------------------------------------------------------- fake device
class FakeConn:
	def __init__(self, box):
		self.box = box
		self.users = len(box["users"])
		self.fingers = 0
		self.records = len(box["punches"])
		self.users_cap, self.rec_cap = 1000, 100000

	def disable_device(self): pass
	def enable_device(self): pass
	def disconnect(self): pass
	def read_sizes(self): return True
	def get_device_name(self): return "Fake K40"
	def get_serialnumber(self): return "SN-" + self.box["name"]
	def get_platform(self): return "ZEM560"
	def get_firmware_version(self): return "Ver 6.60"
	def get_mac(self): return "00:17:61:00:00:01"
	def get_time(self): return datetime.now() - timedelta(seconds=5)
	def set_time(self, t): self.box["clock_set"] = True
	def restart(self): self.box["restarted"] = True
	def clear_attendance(self): self.box["punches"] = []

	def get_attendance(self):
		return [SimpleNamespace(user_id=u, timestamp=t, punch=s, status=1) for u, t, s in self.box["punches"]]

	def get_users(self):
		return [SimpleNamespace(uid=i + 1, user_id=u, name=n, privilege=0, card=0) for i, (u, n) in enumerate(self.box["users"])]

	def set_user(self, uid=None, name="", privilege=0, password="", group_id="", user_id="", card=0):
		self.box["users"].append((user_id, name))


BOXES = {}


class FakeZK:
	def __init__(self, ip, port=4370, password=0, timeout=10, force_udp=False, ommit_ping=False):
		self.key = f"{ip}:{port}"

	def connect(self):
		if self.key not in BOXES:
			raise Exception("timed out")
		return FakeConn(BOXES[self.key])


# ---------------------------------------------------------------- checks
def check_rules():
	t0 = datetime(2026, 12, 1, 9, 0)
	r = DirectionRule("AUTO", Rules())
	ok("first punch is IN", r.decide(Punch("1", t0), None) == ARRIVAL)
	ok("next punch is OUT", r.decide(Punch("1", t0 + timedelta(hours=4)), Reading(t0, ARRIVAL)) == DEPARTURE)
	ok("press within 2 min is a repeat", r.decide(Punch("1", t0 + timedelta(seconds=50)), Reading(t0, ARRIVAL)) == REPEAT)
	ok("IN older than 14 h starts a new IN", r.decide(Punch("1", t0 + timedelta(hours=15)), Reading(t0, ARRIVAL)) == ARRIVAL)
	ok("device state 1 means OUT", r.decide(Punch("1", t0, 1), None) == DEPARTURE)
	day = DirectionRule("AUTO", Rules(new_day_starts_in=True, open_shift_limit=timedelta(hours=20)))
	ok("new day starts IN when enabled", day.decide(Punch("1", t0 + timedelta(hours=16)), Reading(t0, ARRIVAL)) == ARRIVAL)
	ok("IN-only device always IN", DirectionRule("IN").decide(Punch("1", t0 + timedelta(hours=3)), Reading(t0, ARRIVAL)) == ARRIVAL)
	custom = Rules.from_settings({"in_codes": "7", "out_codes": "8", "repeat_window": 0})
	ok("custom device codes", DirectionRule("AUTO", custom).decide(Punch("1", t0, 8), None) == DEPARTURE)
	ok("bad codes fall back", Rules.from_settings({"in_codes": "x"}).arrival_codes == frozenset({0, 4}))


def check_settings_validation():
	def attempt(rows):
		s = frappe.get_doc("ZKT Settings")  # fresh each time, as the form would send it
		s.set("devices", [])
		for name, ip, port in rows:
			s.append("devices", {"device_id": name, "ip": ip, "port": port, "enabled": 1})
		return _raises(s.save)

	ok("duplicate device name refused", attempt([("a", "10.0.0.1", 4370), ("a", "10.0.0.2", 4370)]))
	ok("same address and port refused", attempt([("a", "10.0.0.1", 4370), ("b", "10.0.0.1", 4370)]))
	ok("same address, other port accepted", not attempt([("a", "10.0.0.1", 4370), ("b", "10.0.0.1", 4371)]))
	ok("port out of range refused", attempt([("a", "10.0.0.1", 70000)]))


def _raises(fn, kind=frappe.ValidationError):
	try:
		fn()
	except kind:
		frappe.clear_messages()
		return True
	return False


def _employee(company, number, name):
	gender = frappe.get_all("Gender", pluck="name", limit=1)[0]
	e = frappe.get_doc(
		{
			"doctype": "Employee",
			"first_name": name,
			"gender": gender,
			"date_of_birth": "1990-01-01",
			"date_of_joining": "2020-01-01",
			"company": company,
			"status": "Active",
			"attendance_device_id": number,
		}
	).insert(ignore_permissions=True)
	return e.name


def check_sync():
	from .sync import collect_now, device_users, erase_device, push_employees, test_connection

	if not frappe.db.exists("DocType", "Employee Checkin"):
		ok("sync skipped: HR app not installed", True)
		return
	company = frappe.get_all("Company", pluck="name", limit=1)
	if not company:
		ok("sync skipped: no Company", True)
		return
	a = _employee(company[0], "9001", "Zed Alpha")
	b = _employee(company[0], "9002", "Zed Beta")
	day = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
	at = lambda h, m=0: day + timedelta(hours=h, minutes=m)
	BOXES.clear()
	BOXES["10.9.9.1:4370"] = {"name": "front", "users": [("9001", "Alpha"), ("9002", "Beta"), ("777", "Visitor")],
		"punches": [("9001", at(9), 255), ("9001", at(9, 1), 255), ("9001", at(14), 255), ("9002", at(8, 30), 255), ("777", at(10), 255),
		            ("9001", day - timedelta(days=30), 255), ("9002", datetime.now() + timedelta(days=3), 255)]}
	BOXES["10.9.9.1:4371"] = {"name": "back", "users": [], "punches": [("9001", at(13), 255), ("9001", at(18), 255), ("9002", at(17, 30), 255)]}

	s = frappe.get_doc("ZKT Settings")
	s.set("devices", [])
	s.append("devices", {"device_id": "zk-front", "ip": "10.9.9.1", "port": 4370, "enabled": 1, "punch_direction": "AUTO"})
	s.append("devices", {"device_id": "zk-back", "ip": "10.9.9.1", "port": 4371, "enabled": 1, "punch_direction": "AUTO"})
	s.append("devices", {"device_id": "zk-dead", "ip": "10.9.9.9", "port": 4370, "enabled": 1})
	s.employee_field, s.only_active, s.skip_future_punches, s.repeat_window = "Attendance Device ID", 1, 1, 2
	s.import_from = (day - timedelta(days=7)).date()
	s.update_shift_sync = 0
	s.save()

	result = collect_now(force=1)
	rows = frappe.get_all("Employee Checkin", filters={"employee": a}, fields=["time", "log_type", "device_id"], order_by="time")
	ok("two doors read as one day", [r.log_type for r in rows] == ["IN", "OUT", "IN", "OUT"], [(str(r.time), r.log_type, r.device_id) for r in rows])
	ok("repeat press within 2 min dropped", len(rows) == 4)
	ok("punch before import date skipped", not any(r.time < day for r in rows))
	brow = frappe.get_all("Employee Checkin", filters={"employee": b}, pluck="log_type", order_by="time")
	ok("future punch skipped, other employee IN/OUT", brow == ["IN", "OUT"], brow)
	ok("unknown device user ignored", not frappe.db.exists("Employee Checkin", {"device_id": "zk-front", "time": at(10)}))
	ok("unreachable device reported", any("zk-dead" in line for line in result["lines"]), result["lines"])
	dead = [d for d in frappe.get_doc("ZKT Settings").devices if d.device_id == "zk-dead"][0]
	ok("fail count increases", dead.fail_count == 1 and not dead.last_run)
	front = [d for d in frappe.get_doc("ZKT Settings").devices if d.device_id == "zk-front"][0]
	ok("last read and result saved", bool(front.last_run) and "OK" in (front.last_status or ""))
	ok("totals returned", result["totals"]["added"] == 6, result["totals"])

	again = collect_now(force=1)
	ok("second sync adds nothing", again["totals"]["added"] == 0 and frappe.db.count("Employee Checkin", {"employee": a}) == 4)
	waited = collect_now(force=0)
	ok("wait time respected without force", waited["totals"]["devices_ok"] == 0, waited["totals"])
	only = collect_now(force=1, device_id="zk-back")
	ok("single-device sync", only["totals"]["devices_ok"] == 1)

	info = test_connection("zk-front")
	ok("test connection reports serial and drift", info["serial"] == "SN-front" and abs(info["drift_seconds"]) < 30, info)
	users = device_users("zk-front")["users"]
	ok("device users matched to employees", {u["user_id"]: bool(u["employee"]) for u in users} == {"9001": True, "9002": True, "777": False})
	pushed = push_employees("zk-back")
	ok("employees added to device", {"9001", "9002"} <= set(pushed["added"]) and "777" not in pushed["added"], pushed)
	ok("erase refuses wrong confirmation", _raises(lambda: erase_device("zk-front", confirm="nope")))
	erase_device("zk-front", confirm="zk-front")
	ok("erase clears device memory", BOXES["10.9.9.1:4370"]["punches"] == [])

	from .hub import data

	hub = data()
	ok("hub data loads", "devices" in hub and hub.get("present") is not None)
	from zkt_integration.zkt_integration.report.zkt_punch_report.zkt_punch_report import execute

	cols, rep, _m, chart, summary = execute({"from_date": str(day.date()), "to_date": str(day.date()), "employee": a})
	ok("punch report hours", rep and rep[0]["hours"] == 8.0 and rep[0]["status"] == "Complete", rep)


def check_roles():
	from .roles import compare_roles, duplicate_role

	source = next((r for r in ("Accounts User", "Stock User", "HR User", "Blogger", "Knowledge Base Editor") if frappe.db.exists("Role", r)), None)
	if not source:
		ok("roles skipped: no sample role", True)
		return
	ok("refuses an existing name", _raises(lambda: duplicate_role(source, "System Manager")))
	user = frappe.get_doc({"doctype": "User", "email": "zkt.role.test@example.com", "first_name": "Role", "send_welcome_email": 0}).insert(ignore_permissions=True)
	user.add_roles(source)
	report = frappe.get_all("Has Role", filters={"parenttype": "Report", "role": source}, pluck="parent", limit=1)
	summary = duplicate_role(source, "ZKT Copy Role", copy_users=1, copy_pages=1, copy_workspaces=1)
	ok("role created with DocType rules", frappe.db.exists("Role", "ZKT Copy Role") and summary["doctypes"] > 0, summary)
	diff = compare_roles(source, "ZKT Copy Role")
	ok("copy has identical rights", not diff["diff"] and diff["a"] == diff["b"], diff["diff"][:3])
	ok("user received the new role", "ZKT Copy Role" in frappe.get_roles(user.name))
	if report:
		custom = frappe.db.get_value("Custom Role", {"report": report[0]})
		roles = frappe.get_all("Has Role", filters={"parenttype": "Custom Role", "parent": custom}, pluck="role")
		ok("report access copied, old roles kept", "ZKT Copy Role" in roles and source in roles, report[0])

	tester = frappe.get_doc({"doctype": "User", "email": "zkt.role.only@example.com", "first_name": "Only", "send_welcome_email": 0}).insert(ignore_permissions=True)
	tester.add_roles("ZKT Copy Role")
	frappe.clear_cache()
	sample = frappe.get_all("Custom DocPerm", filters={"role": "ZKT Copy Role", "read": 1, "permlevel": 0, "if_owner": 0}, pluck="parent", limit=1)
	if sample:
		allowed = frappe.has_permission(sample[0], "read", user=tester.name)
		ok("new role grants real access", allowed, sample[0])
	# the source still works the same after its DocTypes moved to custom rules
	diff2 = compare_roles(source, "ZKT Copy Role")
	ok("source rights unchanged", diff2["a"] == diff["a"])


def check_colour():
	from .site_colour import COLOURS, applies, config

	doc = frappe.get_doc("Site Colour Settings")
	doc.enabled = 0
	ok("no colour when off", config(doc) is None)
	doc.auto_enabled = 0
	doc.enabled, doc.colour, doc.intensity, doc.when_to_apply, doc.show_to = 1, "Teal", "Strong", "Always", "Everyone"
	cfg = config(doc)
	ok("colour config built", cfg and cfg["hex"] == COLOURS["Teal"] and cfg["light"] == [20, 48])
	doc.when_to_apply, doc.url_match = "Only when the site address contains", "no-such-host-xyz"
	ok("address rule hides colour", not applies(doc))
	doc.when_to_apply = "Except when the site address contains"
	ok("except rule shows colour", applies(doc))
	doc.when_to_apply, doc.show_to = "Always", "Everyone except System Managers"
	ok("hidden from System Managers when asked", not applies(doc, "Administrator"))
	doc.show_to, doc.colour, doc.custom_colour = "Everyone", "Custom", "nope"
	ok("bad custom colour refused", _raises(doc.save))
	ok("21 ready colours", len(COLOURS) == 21)


def check_install():
	"""A fresh install and an update both end with usable settings."""
	from .install import after_migrate

	name = "Site Colour Settings"
	times = {"change_at": "0:00:00", "dark_from": "19:00:00", "dark_to": "6:00:00"}

	def settled():
		frappe.clear_document_cache(name, name)
		doc = frappe.get_doc(name)
		return all(str(doc.get(k)).zfill(8) == v.zfill(8) for k, v in times.items()) and doc.sidebar_enabled and len(doc.time_slots) == 4

	frappe.db.delete("Singles", {"doctype": name})
	frappe.db.delete("Site Colour Time Slot", {"parent": name})
	after_migrate()
	ok("fresh install gets its defaults, not the time of day", settled())
	frappe.db.delete("Singles", {"doctype": name, "field": ["in", [*times, "filled_version", "sidebar_enabled"]]})
	frappe.db.set_single_value(name, "colour", "Teal")
	after_migrate()
	ok("update fills the new settings and keeps the old", settled() and frappe.db.get_single_value(name, "colour") == "Teal")
	frappe.db.set_single_value(name, "sidebar_enabled", 0)
	after_migrate()
	ok("later updates change nothing", not frappe.db.get_single_value(name, "sidebar_enabled"))


def check_auto_colour():
	from .auto_colour import CLOCK, COLOURS, CONTRAST, ENDLESS, IN_ORDER, OWN_SET, SETS, SHUFFLED, WEEKDAY, Plan

	noon = datetime(2026, 12, 17, 12)  # a Thursday
	base = {"auto_enabled": 1, "rotation_start": "2026-12-17", "colour": "Grey"}

	def days(n, **settings):
		plan = Plan({**base, **settings})
		return [plan.at(noon + timedelta(days=i)) for i in range(n)]

	ok("off means the fixed colour", Plan({**base, "auto_enabled": 0}).at(noon)["name"] == "Grey")
	for order in (CONTRAST, SHUFFLED, IN_ORDER):
		seen = [d["name"] for d in days(210, rotation_order=order)]
		ok(f"{order}: never the same two days running", all(a != b for a, b in zip(seen, seen[1:])))
		ok(f"{order}: every colour once per pass", all(len(set(seen[i : i + 21])) == 21 for i in range(0, 210, 21)))
	ok("every colour set is usable", all(len({d["name"] for d in days(21, colour_set=s)}) == len(SETS[s]) for s in SETS))
	fresh = [d["hex"] for d in days(60, colour_set=ENDLESS)]
	ok("endless colours do not repeat", len(set(fresh)) == 60)
	own = [d["hex"] for d in days(4, colour_set=OWN_SET, own_colours="Teal, #123456", rotation_order=IN_ORDER)]
	ok("own colours alternate", own == [COLOURS["Teal"], "#123456"] * 2, own)

	late = Plan({**base, "change_at": "06:00:00", "rotation_order": IN_ORDER})
	ok("change at 06:00 keeps the night on one colour", late.at(datetime(2026, 12, 18, 5, 59)) == late.at(datetime(2026, 12, 17, 23)))
	ok("and changes it at 06:00", late.at(datetime(2026, 12, 18, 6))["name"] != late.at(datetime(2026, 12, 18, 5, 59))["name"])
	week = Plan({**base, "auto_mode": WEEKDAY, "thursday": "Lime"})
	ok("weekday colour", week.at(noon)["name"] == "Lime" and week.at(noon + timedelta(days=1))["name"] == "Grey")
	clock = Plan({**base, "auto_mode": CLOCK, "time_slots": [{"from_time": "06:00:00", "colour": "Amber"}, {"from_time": "20:00:00", "colour": "Indigo"}]})
	ok("time slot passes midnight", clock.at(datetime(2026, 12, 17, 3))["name"] == "Indigo" and clock.at(noon)["name"] == "Amber")

	party = {"occasion": "New Year", "from_date": "2020-12-31", "to_date": "2021-01-01", "every_year": 1, "colour": "Fuchsia", "show_label": 1}
	plan = Plan({**base, "special_days": [party]})
	ok("special day wins, across the year end", all(plan.at(datetime(2027, *d))["label"] == "New Year" for d in ((1, 1), (12, 31))))
	ok("and ends on time", plan.at(datetime(2027, 1, 2))["label"] == "")
	night = Plan({**base, "auto_dark": 1, "dark_from": "19:00:00", "dark_to": "06:00:00"})
	ok("dark at night only", [night.at(datetime(2026, 12, 17, h))["dark"] for h in (2, 12, 20)] == [1, 0, 1])
	steps = night.segments(noon, 8)
	ok("schedule matches the rule at every step", all(night.at(m) == a for m, a in steps) and len(steps) > 16, len(steps))

	from .site_colour import config, forecast, next_colour, set_colour

	set_colour(auto=1)
	before = config()
	ok("schedule reaches the browser", before["auto"] and len(before["schedule"]) >= 8)
	ok("next colour moves on for everyone", next_colour()["hex"] == before["schedule"][1]["hex"])
	ok("choosing a colour stops the rotation", not set_colour(colour="Teal")["auto"])
	doc = frappe.get_doc("Site Colour Settings").as_dict()
	doc.update(auto_enabled=1, auto_mode=WEEKDAY)
	ok("forecast of unsaved settings", len(forecast(frappe.as_json(doc))) == 14)
	doc = frappe.get_doc("Site Colour Settings")
	doc.update({"auto_enabled": 1, "auto_mode": "Rotate Through Colours", "colour_set": OWN_SET, "own_colours": "Teal, Mauve"})
	ok("unknown own colour refused", _raises(doc.save))


def check_sidebar():
	from . import sidebar

	if not sidebar.needed():
		ok("sidebar stays off on this version", sidebar.items("ZKT Integration") == {"shortcuts": [], "cards": []})
		return
	doc = frappe.get_doc("Site Colour Settings")
	doc.update({"sidebar_enabled": 1, "sidebar_style": "Single List", "sidebar_width": 900})
	doc.save()
	conf = sidebar.config()
	ok("sidebar settings reach the browser", conf["style"] == "list" and conf["width"] == 320, conf)
	menu = sidebar.items("ZKT Integration")
	ok("menu of a workspace", {"ZKT Hub", "ZKT Settings"} <= {s["label"] for s in menu["shortcuts"]} and menu["cards"])
	ok("unknown workspace is empty", sidebar.items("no such page")["cards"] == [])
	user = frappe.get_doc({"doctype": "User", "email": "zkt-check@example.com", "first_name": "Zed", "send_welcome_email": 0}).insert(ignore_permissions=True)
	user.add_roles("Blogger")
	frappe.set_user(user.name)
	try:
		refused = False
		try:
			sidebar.items("ZKT Integration")
		except frappe.PermissionError:
			refused = True
			frappe.clear_messages()
		ok("no menu without access to the workspace", refused)
	finally:
		frappe.set_user("Administrator")
	doc.sidebar_enabled = 0
	doc.save()
	ok("sidebar can be switched off", sidebar.config() is None)


def check_desk_options():
	from . import desk_options, sidebar
	from .site_colour import applies, config, parts

	name = "Site Colour Settings"
	doc = frappe.get_doc(name)
	doc.update({"enabled": 1, "auto_enabled": 0, "apply_to": "Sidebar and Header", "when_to_apply": "Always", "show_to": "Everyone"})
	doc.save()
	ok("where: sidebar and header", parts(doc) == ["sidebar", "header"])
	doc.update({"apply_to": "Choose Parts", "tint_sidebar": 0, "tint_header": 0, "tint_page": 1, "tint_cards": 0, "tint_controls": 1, "tint_dialogs": 0})
	doc.save()
	ok("where: chosen parts reach the browser", config()["parts"] == ["page", "controls"])
	doc.update({"tint_page": 0, "tint_controls": 0})
	ok("where: at least one part", _raises(doc.save))
	doc.reload()

	doc.set("only_roles", [{"role": "Accounts Manager"}])
	doc.save()
	ok("only for roles: not for others", not applies(doc, "Guest"))
	doc.set("only_roles", [])
	doc.set("skip_users", [{"user": "Administrator"}])
	doc.save()
	ok("never for these users", not applies(doc, "Administrator"))
	doc.set("skip_users", [])
	doc.active_from = add_days(nowdate(), 1)
	doc.save()
	ok("not before the first day", not applies(doc, "Administrator"))
	doc.active_from, doc.active_to = add_days(nowdate(), -3), add_days(nowdate(), -1)
	doc.save()
	ok("not after the last day", not applies(doc, "Administrator"))
	doc.active_from = doc.active_to = None
	doc.update({"show_label": 1, "label_text": "TEST", "show_watermark": 1, "watermark_text": "", "label_position": "Bottom Left"})
	doc.save()
	cfg = config()
	ok("label position and watermark", cfg["label_position"] == "Bottom Left" and cfg["watermark"] == "TEST")

	doc.update({"show_notice": 1, "notice_text": "Downtime at 22:00", "notice_kind": "Warning"})
	doc.save()
	ok("notice reaches the browser", desk_options.config()["notice"]["kind"] == "warning")
	ok("a closed notice is known again", desk_options.config()["notice"]["id"] == desk_options.config()["notice"]["id"])
	doc.notice_from, doc.notice_to = "2027-01-02 10:00:00", "2027-01-01 10:00:00"
	ok("notice cannot end before it starts", _raises(doc.save))
	doc.reload()

	doc.update({"hide_help": 1, "hide_menu_apps": 1, "force_theme": "Dark", "custom_css": ".x{}"})
	doc.set("hidden_workspaces", [{"workspace": "ZKT Integration"}])
	doc.update({"sidebar_enabled": 1, "sidebar_spacing": "Spacious", "header_gap": 99})
	doc.save()
	opt = desk_options.config()
	ok("administrator options reach the browser", opt["hide_help"] and {"Apps", "Toggle Theme"} <= set(opt["menu"]) and opt["theme"] == "dark")
	if sidebar.needed():
		conf = sidebar.config()
		ok("sidebar look and hidden workspaces", conf["spacing"] == "Spacious" and conf["header_gap"] == 40 and conf["hidden"] == ["ZKT Integration"])

	# a System Manager who is not the Administrator
	email = "zkt-manager@example.com"
	if not frappe.db.exists("User", email):
		frappe.get_doc({"doctype": "User", "email": email, "first_name": "Mona", "send_welcome_email": 0}).insert(ignore_permissions=True)
	frappe.get_doc("User", email).add_roles("System Manager", "Workspace Manager")
	frappe.set_user(email)
	try:
		mine = frappe.get_doc(name)
		mine.update({"hide_help": 0, "custom_css": "body{display:none}", "label_text": "MINE"})
		mine.save()
		frappe.set_user("Administrator")
		frappe.clear_document_cache(name, name)
		saved = frappe.get_doc(name)
		ok("administrator options untouched by a System Manager", saved.hide_help == 1 and saved.custom_css == ".x{}" and saved.label_text == "MINE")

		saved.lock_settings = 1
		saved.lock_workspaces = 1
		saved.save()
		frappe.set_user(email)
		mine = frappe.get_doc(name)
		mine.label_text = "AGAIN"
		ok("locked settings refused to a System Manager", _raises(mine.save, frappe.PermissionError))
		ok("locked workspaces refused by the server", _raises(lambda: desk_options.new_page(new_page=frappe.as_json({"title": "Mine", "public": 1, "icon": "", "parent": "", "indicator_color": ""})), frappe.PermissionError))
		ok("locked workspace cannot be saved directly", _raises(lambda: frappe.get_doc("Workspace", "ZKT Integration").save(), frappe.PermissionError))
		ok("buttons hidden for others", desk_options.config()["workspaces_locked"] == 1)
	finally:
		frappe.set_user("Administrator")
		frappe.clear_messages()
	routed = frappe.get_hooks("override_whitelisted_methods").get("frappe.desk.doctype.workspace.workspace.save_page")
	ok("workspace methods pass the lock first", routed and routed[-1] == "zkt_integration.desk_options.save_page")
	ok("administrator may still edit workspaces", not desk_options.config()["workspaces_locked"])
	frappe.flags.in_test, before = False, frappe.flags.in_test
	try:
		frappe.get_doc("Workspace", "ZKT Integration").save()
		ok("administrator saves a locked workspace", True)
	except Exception as e:
		ok("administrator saves a locked workspace", False, e)
	finally:
		frappe.flags.in_test = before

	saved = frappe.get_doc(name)
	saved.update({"lock_settings": 0, "lock_workspaces": 0, "show_notice": 0, "show_watermark": 0, "show_label": 0, "force_theme": "Let Each User Choose",
		"hide_menu_apps": 0, "custom_css": "", "apply_to": "Whole Desk", "sidebar_spacing": "Normal", "header_gap": 4, "enabled": 0})
	saved.set("hidden_workspaces", [])
	saved.save()


def check_v22():
	from . import desk_options, sidebar
	from .auto_colour import Plan
	from .install import fill_missing

	name = "Site Colour Settings"
	# settings never stored read as their defaults, and repair stores them
	keep = frappe.db.sql("select field, value from `tabSingles` where doctype=%s and field in ('show_icons','show_search','header_gap','sidebar_enabled')", name)
	frappe.db.delete("Singles", {"doctype": name, "field": ["in", ["show_icons", "show_search", "header_gap", "sidebar_enabled"]]})
	frappe.clear_document_cache(name, name)
	if sidebar.needed():
		conf = sidebar.config()
		ok("never-saved settings use their defaults", conf and conf["icons"] == 1 and conf["search"] == 1 and conf["header_gap"] == 4, conf and (conf["icons"], conf["search"], conf["header_gap"]))
	ok("setup check lists them", {"show_icons", "show_search"} <= set(desk_options.check_setup()["missing"]))
	ok("repair stores them", {"show_icons", "header_gap"} <= set(fill_missing()) and not desk_options.check_setup()["missing"])
	for field, value in keep:
		frappe.db.set_single_value(name, field, value, update_modified=False)
	frappe.clear_document_cache(name, name)

	# weekends
	base = {"auto_enabled": 1, "rotation_start": "2026-12-14", "colour": "Grey", "weekend_colour": "Rose", "weekend_days": "Friday and Saturday"}
	plan = Plan(base)
	friday, sunday = datetime(2026, 12, 18, 12), datetime(2026, 12, 20, 12)
	ok("weekend colour on days off", plan.at(friday)["name"] == "Rose" and plan.at(sunday)["name"] != "Rose")
	party = {"occasion": "Day", "from_date": "2026-12-18", "every_year": 0, "colour": "Lime"}
	ok("special day beats the weekend", Plan({**base, "special_days": [party]}).at(friday)["name"] == "Lime")

	doc = frappe.get_doc(name)
	doc.update({"sidebar_enabled": 1, "show_notice": 1, "notice_text": "Hello", "notice_link": "javascript:alert(1)"})
	doc.set("pinned_workspaces", [{"workspace": "ZKT Integration"}])
	ok("notice link must be a page or web address", _raises(doc.save))
	doc.reload()
	doc.update({"sidebar_enabled": 1, "show_notice": 1, "notice_text": "Hello", "notice_link": "/app/zkt-hub"})
	doc.set("pinned_workspaces", [{"workspace": "ZKT Integration"}])
	doc.set("notice_roles", [{"role": "Accounts Manager"}])
	doc.save()
	ok("notice only for chosen roles", desk_options.config()["notice"] is None or "Accounts Manager" in frappe.get_roles())
	doc.set("notice_roles", [])
	doc.save()
	ok("notice link kept", desk_options.config()["notice"]["link"] == "/app/zkt-hub")
	if sidebar.needed():
		ok("pinned workspaces reach the browser", sidebar.config()["pinned"] == ["ZKT Integration"])

	token = frappe.generate_hash(length=8)
	file = frappe.get_doc({"doctype": "File", "file_name": f"zkt-logo-{token}.png", "content": f"zkt-{token}".encode(), "is_private": 1}).insert(ignore_permissions=True)
	doc.sidebar_logo = file.file_url
	doc.save()
	ok("private logo made public", doc.sidebar_logo.startswith("/files/"), doc.sidebar_logo)
	doc.update({"show_notice": 0, "notice_link": "", "sidebar_logo": ""})
	doc.set("pinned_workspaces", [])
	doc.save()


def check_tables():
	from . import desk_options
	from .install import wide_list_options

	conf = desk_options.config()["tables"]
	ok("tables: wide tables and lists on by default", conf["wide_tables"] == 1 and conf["wide_lists"] == 1 and conf["resize"] == 1, conf)
	ok("tables: usual widths", (conf["min_width"], conf["default_width"], conf["max_width"]) == (60, 140, 600), conf)

	doc = frappe.get_doc("Site Colour Settings")
	doc.update({"table_min_width": 5, "table_max_width": 9000, "table_default_width": 1, "list_columns": 99})
	doc.save()
	ok("tables: widths kept in sensible limits", (doc.table_min_width, doc.table_max_width, doc.table_default_width, doc.list_columns) == (40, 1200, 40, 30))
	doc.update({"table_min_width": 300, "table_max_width": 100, "table_default_width": 140, "list_columns": 0})
	doc.save()
	ok("tables: widest is never below narrowest", doc.table_max_width == 300 and doc.table_default_width == 300)
	doc.update({"table_min_width": 60, "table_max_width": 600, "table_default_width": 140})
	doc.save()

	field = frappe.get_meta("List View Settings").get_field("total_fields")
	if field and field.fieldtype == "Select":
		ok("lists: List Settings allows up to 30 columns", (field.options or "").rstrip().endswith("\n30"), field.options)
		lvs = frappe.new_doc("List View Settings")
		lvs.name = f"ZKT Check {frappe.generate_hash(length=6)}"
		lvs.total_fields = "18"
		lvs.flags.name_set = True
		lvs.insert(ignore_permissions=True)
		ok("lists: 18 columns can be saved", frappe.db.get_value("List View Settings", lvs.name, "total_fields") == "18")
		wide_list_options()
		ok("lists: setting the limit twice is harmless", frappe.db.count("Property Setter", {"doc_type": "List View Settings", "field_name": "total_fields", "property": "options"}) == 1)
	else:
		ok("lists: version 16 has no column limit to lift", True)


def check_install_doctor():
	import os

	from . import desk_options

	ok("doctor: a clean install has no problems", desk_options.install_problems() == [], desk_options.install_problems())
	stray = os.path.join(frappe.get_app_path("zkt_integration"), "zkt_integration", "hooks.py")
	if not os.path.exists(stray):
		try:
			open(stray, "w").close()
			ok("doctor: finds an app unzipped one folder too deep", any("too deep" in p for p in desk_options.install_problems()))
		finally:
			os.remove(stray)
	ok("doctor: setup check carries the problems", "problems" in desk_options.check_setup())


def run():
	RESULTS.clear()
	from .journal import STATUS_CACHE_KEY, read_status

	saved_status = read_status()
	real_commit = frappe.db.commit
	real_zk = zk_device.zk_class
	frappe.db.commit = lambda *a, **k: None
	zk_device.zk_class = lambda: FakeZK
	try:
		for check in (check_rules, check_settings_validation, check_sync, check_roles, check_colour, check_install, check_auto_colour, check_desk_options, check_v22, check_tables, check_install_doctor, check_sidebar):
			try:
				check()
			except Exception as trouble:
				frappe.clear_messages()
				ok(f"{check.__name__} crashed", False, repr(trouble)[:300])
	finally:
		zk_device.zk_class = real_zk
		frappe.db.commit = real_commit
		frappe.db.rollback()
		frappe.clear_cache()
		if saved_status:
			frappe.cache.set_value(STATUS_CACHE_KEY, saved_status, expires_in_sec=7 * 24 * 3600)
		else:
			frappe.cache.delete_value(STATUS_CACHE_KEY)
	passed = sum(1 for r in RESULTS if r[0])
	for good, name, detail in RESULTS:
		print(("PASS " if good else "FAIL ") + name + ("" if good or not detail else f"  -> {detail}"))
	print(f"\n{passed}/{len(RESULTS)} checks passed")
	return {"passed": passed, "total": len(RESULTS)}
