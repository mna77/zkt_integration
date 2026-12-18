"""Desk colour per site, so a test system never looks like production.

The settings are turned into a small config in the boot; the browser builds
CSS custom properties from it (public/js/zkt_integration.js). Only Frappe's own
theme variables are overridden, so the desk stylesheet is never fought.

When the colour changes by itself, the boot also carries the changes of the
coming days (see auto_colour.py). Each browser switches on time by its own
clock, with no request, no background job and no reload.
"""

from datetime import timedelta
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import cint, get_system_timezone, getdate, now_datetime, nowdate

from .auto_colour import COLOURS, ENDLESS, OWN_SET, ROTATE, SETS, Plan

SETTINGS = "Site Colour Settings"
SCHEDULE_DAYS = 8

# percent of the colour mixed into the page / bars, for light and dark themes
INTENSITY = {
	"Very Light": (4, 12, 8, 18),
	"Light": (7, 20, 12, 26),
	"Medium": (12, 32, 18, 36),
	"Strong": (20, 48, 26, 48),
}


PARTS = ("sidebar", "header", "page", "cards", "controls", "dialogs")
PRESETS = {
	"Whole Desk": PARTS,
	"Sidebar and Header": ("sidebar", "header"),
	"Sidebar Only": ("sidebar",),
	"Page Header Only": ("header",),
	"Page Background Only": ("page",),
	# names used by 1.0
	"Bars Only": ("sidebar", "header"),
	"Navbar Only": ("header",),
}


def parts(doc):
	"""Which parts of the screen take the colour."""
	if doc.apply_to == "Choose Parts":
		return [p for p in PARTS if cint(doc.get(f"tint_{p}"))]
	return list(PRESETS.get(doc.apply_to or "Whole Desk", PARTS))


def applies(doc, user=None):
	"""Should this user on this site see the colour right now?"""
	if not cint(doc.enabled):
		return False
	user = user or frappe.session.user
	if doc.show_to == "System Managers only" and "System Manager" not in frappe.get_roles(user):
		return False
	if doc.show_to == "Everyone except System Managers" and "System Manager" in frappe.get_roles(user):
		return False

	roles = {r.role for r in doc.get("only_roles") or []}
	if roles and not roles & set(frappe.get_roles(user)):
		return False
	if user in {r.user for r in doc.get("skip_users") or []}:
		return False
	today = getdate(nowdate())
	if (doc.active_from and today < getdate(doc.active_from)) or (doc.active_to and today > getdate(doc.active_to)):
		return False

	rule, match = doc.when_to_apply or "Always", (doc.url_match or "").strip().lower()
	host = (frappe.local.site or "").lower() + " " + (frappe.utils.get_url() or "").lower()
	if rule == "Only in Developer Mode":
		return bool(frappe.conf.developer_mode)
	if rule == "Only when the site address contains" and match:
		return match in host
	if rule == "Except when the site address contains" and match:
		return match not in host
	return True


def _epoch(moment, tz):
	return int(moment.replace(tzinfo=tz).timestamp() * 1000)


def schedule(doc, days=SCHEDULE_DAYS):
	"""The coming changes as [{t: epoch ms, hex, name, why, label, dark}]."""
	tz = ZoneInfo(get_system_timezone())
	start = now_datetime().replace(microsecond=0)
	return [{"t": _epoch(moment, tz), **answer} for moment, answer in Plan(doc).segments(start, days)]


def config(doc=None, user=None, force=False):
	doc = doc or frappe.get_cached_doc(SETTINGS)
	if not force and not applies(doc, user):
		return None
	page_l, bar_l, page_d, bar_d = INTENSITY.get(doc.intensity or "Light", INTENSITY["Light"])
	steps = schedule(doc)
	return {
		"hex": steps[0]["hex"],
		"name": steps[0]["name"],
		"area": doc.apply_to or "Whole Desk",
		"parts": parts(doc),
		"light": [page_l, bar_l],
		"dark": [page_d, bar_d] if (doc.dark_mode or "Tint dark theme too") == "Tint dark theme too" else None,
		"stripes": cint(doc.stripes),
		"accent": cint(doc.accent_line),
		"buttons": cint(doc.tint_buttons),
		"label": (doc.label_text or "").strip() if cint(doc.show_label) else "",
		"label_style": doc.label_style or "Pill",
		"label_position": doc.label_position or "Top Centre",
		"label_colour": doc.label_colour or "",
		"label_pulse": cint(doc.label_pulse),
		"watermark": ((doc.watermark_text or doc.label_text or "").strip() if cint(doc.show_watermark) else ""),
		"watermark_strength": doc.watermark_strength or "Faint",
		"title_prefix": (doc.title_prefix or "").strip(),
		"favicon": cint(doc.tint_favicon),
		"auto": cint(doc.auto_enabled),
		"rotates": cint((doc.auto_mode or ROTATE) == ROTATE),
		"schedule": steps if cint(doc.auto_enabled) else [],
		"until": steps[0]["t"] + SCHEDULE_DAYS * 86400000,
	}


def boot(bootinfo):
	try:
		bootinfo.zkt_colour = config()
	except Exception:
		bootinfo.zkt_colour = None


def clear_boot():
	try:
		frappe.cache.delete_key("bootinfo")
	except Exception:
		frappe.clear_cache()


@frappe.whitelist()
def palette():
	return {"colours": COLOURS, "intensities": INTENSITY, "sets": {**SETS, OWN_SET: [], ENDLESS: []}}


@frappe.whitelist()
def set_colour(colour=None, enabled=None, auto=None):
	"""Quick switch used by the hub. Choosing a colour by hand stops the automatic change."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc(SETTINGS)
	if colour:
		if colour not in COLOURS and colour != "Custom":
			frappe.throw(_("Unknown colour {0}").format(colour))
		doc.colour = colour
		doc.auto_enabled = 0
	if enabled is not None:
		doc.enabled = cint(enabled)
	if auto is not None:
		doc.auto_enabled = cint(auto)
		if cint(auto):
			doc.enabled = 1
	doc.save()
	return config(doc)


@frappe.whitelist()
def next_colour():
	"""Move the rotation on by one, for everyone."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc(SETTINGS)
	if not cint(doc.auto_enabled) or (doc.auto_mode or ROTATE) != ROTATE:
		frappe.throw(_("Only a rotation can be moved on to the next colour."))
	doc.rotation_skip = cint(doc.rotation_skip) + 1
	doc.save()
	return config(doc)


@frappe.whitelist()
def forecast(doc, days=14):
	"""The coming days for settings that may not be saved yet."""
	frappe.only_for("System Manager")
	values = frappe._dict(frappe.parse_json(doc))
	for table in ("special_days", "time_slots"):
		values[table] = [frappe._dict(r) for r in values.get(table) or []]
	try:
		plan = Plan(values)
	except (ValueError, TypeError):
		return []  # a date or time is still being typed
	today = now_datetime().replace(hour=0, minute=0, second=0, microsecond=0)
	out = [{"date": str((today + timedelta(days=i)).date()), "parts": []} for i in range(min(cint(days) or 14, 31))]
	last = None
	for i, row in enumerate(out):
		day = today + timedelta(days=i)
		for moment, answer in plan.segments(day, 1):
			if moment.date() == day.date() and answer["hex"] != last:
				row["parts"].append({"time": f"{moment:%H:%M}", **answer})
				last = answer["hex"]
		last = None
	return out


@frappe.whitelist()
def my_config():
	"""The colour this user should see now (after a save)."""
	return config()
