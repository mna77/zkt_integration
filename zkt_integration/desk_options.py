"""Options in Site Colour Settings that only the Administrator controls, and the notice bar.

The Administrator tab is at permission level 1, which only the Administrator role
has, so other System Managers neither see nor change it. Locking workspaces is
checked here on the server: hiding the buttons alone would not stop anyone.
"""

import hashlib

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, get_system_timezone

SETTINGS = "Site Colour Settings"
WORKSPACE = "frappe.desk.doctype.workspace.workspace"
MENU = {
	"hide_menu_session": "Session Defaults",
	"hide_menu_website": "View Website",
	"hide_menu_apps": "Apps",
	"hide_menu_reload": "Reload",
	"hide_menu_theme": "Toggle Theme",
	"hide_menu_width": "Toggle Full Width",
}
ADMIN_FIELDS = (
	"hide_help", "hide_notifications", "hide_search", "hide_onboarding", "hide_form_details", "hide_list_filters",
	"hide_like_comment", "lock_workspaces", "lock_settings",
	"force_theme", "custom_css", *MENU,
)  # fmt: skip


def settings():
	from .sidebar import settings as with_defaults

	return with_defaults()


def is_admin(user=None):
	return (user or frappe.session.user) == "Administrator"


def boot(bootinfo):
	try:
		bootinfo.zkt_desk = config()
	except Exception:
		bootinfo.zkt_desk = None
		frappe.log_error("ZKT desk options could not be read")


def config():
	s = settings()
	theme = s.force_theme if s.force_theme in ("Light", "Dark", "Automatic") else ""
	menu = [label for field, label in MENU.items() if cint(s.get(field))]
	if theme and "Toggle Theme" not in menu:
		menu.append("Toggle Theme")
	return {
		"hide_help": cint(s.hide_help),
		"hide_notifications": cint(s.hide_notifications),
		"hide_search": cint(s.hide_search),
		"hide_onboarding": cint(s.hide_onboarding),
		"hide_form_details": cint(s.hide_form_details),
		"hide_list_filters": cint(s.hide_list_filters),
		"hide_like_comment": cint(s.hide_like_comment),
		"workspaces_locked": cint(s.lock_workspaces) and not is_admin(),
		"theme": theme.lower(),
		"menu": menu,
		"css": s.custom_css or "",
		"notice": notice(s),
		"tables": tables(s),
	}


def tables(s):
	"""Wide child tables and list views, used on version 15 only (version 16 has its own)."""
	return {
		"wide_tables": cint(s.wide_tables),
		"resize": cint(s.table_resize),
		"pin_index": cint(s.table_pin_index),
		"wrap_text": cint(s.table_wrap),
		"table_zebra": cint(s.table_zebra),
		"default_width": cint(s.table_default_width) or 140,
		"min_width": cint(s.table_min_width) or 60,
		"max_width": cint(s.table_max_width) or 600,
		"wide_lists": cint(s.wide_lists),
		"list_resize": cint(s.list_resize),
		"pin_title": cint(s.list_pin_title),
		"list_columns": cint(s.list_columns),
		"list_zebra": cint(s.list_zebra),
	}


def _epoch(value):
	from zoneinfo import ZoneInfo

	return int(get_datetime(value).replace(tzinfo=ZoneInfo(get_system_timezone())).timestamp() * 1000)


def notice(s):
	text = (s.notice_text or "").strip()
	if not cint(s.show_notice) or not text:
		return None
	roles = {r.role for r in s.get("notice_roles") or []}
	if roles and not roles & set(frappe.get_roles()):
		return None
	link = (s.notice_link or "").strip()
	if link and not (link.startswith("/") or link.lower().startswith(("http://", "https://"))):
		link = ""
	return {
		"text": text,
		"kind": (s.notice_kind or "Info").lower(),
		"from": _epoch(s.notice_from) if s.notice_from else 0,
		"to": _epoch(s.notice_to) if s.notice_to else 0,
		"closable": cint(s.notice_dismissible),
		"link": link,
		"link_text": (s.notice_link_text or "").strip() or _("Read more"),
		"id": hashlib.sha1(f"{text}|{s.notice_from}|{s.notice_to}".encode()).hexdigest()[:12],
	}


# ---------------------------------------------------------------- workspace lock
def check_workspace_lock():
	if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch or frappe.flags.in_test:
		return
	if is_admin() or not cint(frappe.db.get_single_value(SETTINGS, "lock_workspaces")):
		return
	frappe.throw(_("Only the Administrator can change workspaces on this site."), frappe.PermissionError)


def workspace_changed(doc, method=None):
	check_workspace_lock()


def _guard(name):
	def call(**kwargs):
		check_workspace_lock()
		# frappe.call passes on only the arguments the real method takes
		return frappe.call(f"{WORKSPACE}.{name}", **kwargs)

	call.__name__ = name
	return frappe.whitelist()(call)


new_page = _guard("new_page")
save_page = _guard("save_page")
update_page = _guard("update_page")
hide_page = _guard("hide_page")
unhide_page = _guard("unhide_page")
duplicate_page = _guard("duplicate_page")
delete_page = _guard("delete_page")
sort_pages = _guard("sort_pages")


# ---------------------------------------------------------------- setup check
@frappe.whitelist()
def check_setup():
	"""What the settings form shows under "Setup Check": is the site up to date?"""
	frappe.only_for("System Manager")
	from . import __version__

	from .install import missing_defaults

	missing = list(missing_defaults())
	installed = frappe.db.get_value("Installed Application", {"app_name": "zkt_integration"}, "app_version")
	return {"version": __version__, "installed": installed, "missing": missing, "problems": install_problems()}


ASSET_FILES = (
	"js/sidebar.js", "js/desk.js", "js/tables.js", "js/zkt_integration.js",
	"css/sidebar.css", "css/tables.css", "css/zkt_integration.css",
)  # fmt: skip


def install_problems():
	"""Mistakes in an update that leave old code running: what is wrong and how to fix it."""
	import os

	problems = []
	app_dir = frappe.get_app_path("zkt_integration")
	public = os.path.join(app_dir, "public")
	if os.path.exists(os.path.join(app_dir, "zkt_integration", "hooks.py")):
		problems.append(
			"The new app was unzipped one folder too deep (a second hooks.py is inside "
			"apps/zkt_integration/zkt_integration/zkt_integration), so the old code still runs. "
			"Delete apps/zkt_integration, unzip the new zip straight into apps/, then migrate and build."
		)
	assets = os.path.join(frappe.local.sites_path, "assets", "zkt_integration")
	if not os.path.exists(assets):
		problems.append("The app's browser files are not published. Run: bench build --app zkt_integration")
	elif os.path.islink(assets):
		if os.path.realpath(assets) != os.path.realpath(public):
			problems.append(
				f"sites/assets/zkt_integration points to {os.path.realpath(assets)}, not to this app. "
				"Run: bench build --app zkt_integration --force"
			)
	else:
		old = [f for f in ASSET_FILES if not _same(os.path.join(public, f), os.path.join(assets, f))]
		if old:
			problems.append(
				"sites/assets/zkt_integration holds an old copy of: " + ", ".join(old)
				+ ". Run: bench build --app zkt_integration --force"
			)
	others = {"desk_sidebar"} & set(frappe.get_installed_apps())
	if others:
		problems.append(
			"The older app " + ", ".join(sorted(others)) + " is still installed and draws its own sidebar. "
			"Uninstall it: bench --site " + frappe.local.site + " uninstall-app desk_sidebar"
		)
	return problems


def _same(a, b):
	import filecmp
	import os

	return os.path.exists(a) and os.path.exists(b) and filecmp.cmp(a, b, shallow=False)


def refresh_assets():
	"""When sites/assets/zkt_integration is a copy (some servers copy instead of linking),
	copy the new files over it, so an update never leaves old browser files in place."""
	import os
	import shutil

	public = frappe.get_app_path("zkt_integration", "public")
	assets = os.path.join(frappe.local.sites_path, "assets", "zkt_integration")
	try:
		if os.path.isdir(assets) and not os.path.islink(assets):
			shutil.copytree(public, assets, dirs_exist_ok=True)
	except OSError:
		pass  # read-only assets: install_problems() tells what to run


def doctor():
	"""bench --site SITE execute zkt_integration.desk_options.doctor"""
	from . import __version__

	data = check_setup()
	print(f"ZKT Integration {__version__} (site set up with {data['installed']})")
	for line in data["problems"] or ["Files: OK"]:
		print(" -", line)
	print(" - Settings never saved:", len(data["missing"]) or "none")
	return data


@frappe.whitelist()
def repair():
	"""Store the default of every setting this site never stored. Saved values stay."""
	frappe.only_for("System Manager")
	from .install import fill_missing

	filled = fill_missing()
	frappe.clear_cache()
	return filled
