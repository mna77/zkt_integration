"""Data for the Version 16 style sidebar on Version 15.

Version 16 has this sidebar itself, so there nothing is sent and the browser
part stays asleep. Permissions are Frappe's own: the links come from the same
class that draws the workspace page.
"""

import frappe
from frappe import _
from frappe.utils import cint

from . import __version__

SETTINGS = "Site Colour Settings"
LINK_KEYS = ("label", "link_type", "link_to", "is_query_report", "report_ref_doctype")


def needed():
	return cint(frappe.__version__.split(".")[0]) == 15


def boot(bootinfo):
	bootinfo.zkt_sidebar = None
	try:
		if needed():
			bootinfo.zkt_sidebar = config()
	except Exception:
		frappe.log_error("ZKT sidebar settings could not be read")


def settings():
	"""The settings, with the doctype's own default for anything this site never stored.
	(A field never saved reads as empty or 0, which would switch things off by mistake.)"""
	doc = frappe.get_cached_doc(SETTINGS)
	stored = set(frappe.db.sql_list("select field from `tabSingles` where doctype=%s", SETTINGS))
	values = frappe._dict(doc.as_dict())
	for field in doc.meta.fields:
		if field.fieldname not in stored and field.default is not None and field.fieldtype not in frappe.model.table_fields:
			values[field.fieldname] = cint(field.default) if field.fieldtype in ("Check", "Int") else field.default
	return values


def config():
	s = settings()
	if not cint(s.sidebar_enabled):
		return None
	return {
		"version": __version__,
		"style": "list" if s.sidebar_style == "Single List" else "rail",
		"start": "collapsed" if s.sidebar_start == "Collapsed" else "open",
		"top_bar": cint(s.keep_top_bar),
		"form_right": cint(s.form_sidebar_right),
		"width": min(320, max(200, cint(s.sidebar_width) or 224)),
		"spacing": s.sidebar_spacing or "Normal",
		"header_gap": min(40, max(0, cint(s.header_gap))),
		"icon_size": s.sidebar_icon_size or "Normal",
		"font_size": s.sidebar_font_size or "Normal",
		"colour": s.sidebar_colour or "Follow the Desk Colour",
		"icons": cint(s.show_icons),
		"section_titles": cint(s.show_section_titles),
		"open_groups": cint(s.open_groups),
		"peek": cint(s.peek_on_hover),
		"no_scrollbar": cint(s.hide_scrollbar),
		"tint_active": cint(s.tint_active) and cint(s.enabled),
		"title": (s.sidebar_title or "").strip(),
		"logo": s.sidebar_logo or "",
		"footer": (s.sidebar_footer or "").strip(),
		"hidden": [r.workspace for r in s.get("hidden_workspaces") or []],
		"pinned": [r.workspace for r in s.get("pinned_workspaces") or []],
		"shortcut": cint(s.collapse_shortcut),
		"search": cint(s.show_search) and not cint(s.hide_search),
		"notifications": cint(s.show_notifications) and not cint(s.hide_notifications),
		"help": not cint(s.hide_help),
	}


@frappe.whitelist()
def items(name):
	"""Shortcuts and cards of one workspace, only what this user may open."""
	from frappe.desk.desktop import Workspace

	if not needed():
		return {"shortcuts": [], "cards": []}
	page = frappe.db.get_value("Workspace", name, ["name", "title", "public", "for_user"], as_dict=True)
	if not page:
		return {"shortcuts": [], "cards": []}
	workspace = Workspace(page)
	own = cint(page.public) or not page.for_user or page.for_user == frappe.session.user
	if not (own and workspace.is_permitted()) and "Workspace Manager" not in frappe.get_roles():
		frappe.throw(_("You do not have access to this workspace."), frappe.PermissionError)

	shortcuts = [
		{
			"label": s.get("label"),
			"link_type": s.get("type"),
			"link_to": s.get("link_to"),
			"url": s.get("url"),
			"doc_view": s.get("doc_view"),
			"kanban_board": s.get("kanban_board"),
			"is_query_report": cint(s.get("is_query_report")),
			"report_ref_doctype": s.get("report_ref_doctype") or s.get("ref_doctype"),
			"filters": s.get("stats_filter"),
		}
		for s in workspace.get_shortcuts() or []
		if s.get("type") != "DocType" or frappe.db.exists("DocType", s.get("link_to"), cache=True)
	]
	cards = []
	for card in groups(workspace):
		links = [link for link in card.get("links") or [] if link.get("link_to") and allowed(workspace, link)]
		if links:
			cards.append(
				{
					"label": _(card.get("label") or ""),
					"links": [
						{**{k: link.get(k) for k in LINK_KEYS}, "label": _(link.get("label") or link.get("link_to"))}
						for link in links
					],
				}
			)
	return {"shortcuts": shortcuts, "cards": cards}


def groups(workspace):
	from frappe.desk.desktop import get_custom_reports_and_doctypes

	cards = workspace.doc.get_link_groups()
	if not workspace.doc.hide_custom:
		cards = cards + (get_custom_reports_and_doctypes(workspace.doc.module) or [])
	return cards


def allowed(workspace, link):
	"""One link to something that isn't installed must not cost the whole menu, so each
	is judged by itself. (Administrator is allowed everything, even what doesn't exist.)"""
	country = link.get("country")
	if country and country != frappe.db.get_default("country"):
		return False
	if not workspace.is_item_allowed(link.get("link_to"), link.get("link_type") or ""):
		return False
	return link.get("link_type") != "DocType" or bool(frappe.db.exists("DocType", link.get("link_to"), cache=True))
