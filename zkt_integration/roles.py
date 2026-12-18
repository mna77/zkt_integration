"""Duplicate a role: same settings, same permissions, a new name.

Frappe reads a DocType's permissions from Custom DocPerm when that DocType has
any, and from the standard DocPerm otherwise. So the copy is made as Custom
DocPerm rows - the same thing Role Permissions Manager writes - which keeps it
safe from being overwritten on the next update.
"""

import frappe
from frappe import _
from frappe.utils import cint

SKIP = {"name", "parent", "parenttype", "parentfield", "idx", "role", "owner", "creation", "modified", "modified_by", "docstatus"}


def _perm_fields():
	return [f.fieldname for f in frappe.get_meta("Custom DocPerm").fields if f.fieldname not in SKIP and f.fieldtype not in ("Section Break", "Column Break")]


def _effective_rows(role):
	"""The rules that actually apply to `role`, one source per DocType."""
	custom_parents = set(frappe.get_all("Custom DocPerm", pluck="parent", distinct=True))
	rows = frappe.get_all("Custom DocPerm", filters={"role": role}, fields=["*"])
	rows += [r for r in frappe.get_all("DocPerm", filters={"role": role, "parenttype": "DocType"}, fields=["*"]) if r.parent not in custom_parents]
	return rows


@frappe.whitelist()
def duplicate_role(source_role, new_role, copy_users=0, copy_pages=1, copy_workspaces=1, copy_profiles=0):
	"""Create `new_role` as a copy of `source_role`. Returns a short summary."""
	frappe.only_for("System Manager")
	new_role = (new_role or "").strip()
	if not frappe.db.exists("Role", source_role):
		frappe.throw(_("Role {0} does not exist.").format(source_role))
	if not new_role:
		frappe.throw(_("Enter a name for the new role."))
	if frappe.db.exists("Role", new_role):
		frappe.throw(_("A role called {0} already exists.").format(frappe.bold(new_role)))

	# 1. the role itself, with every setting of the source
	source = frappe.get_doc("Role", source_role)
	role = frappe.new_doc("Role")
	for f in frappe.get_meta("Role").fields:
		if f.fieldname not in ("role_name", "is_custom") and f.fieldtype not in ("HTML", "Section Break", "Column Break", "Tab Break"):
			role.set(f.fieldname, source.get(f.fieldname))
	role.role_name = new_role
	role.is_custom = 1
	role.insert(ignore_permissions=True)

	# 2. DocType permissions (written directly; the cache is cleared once at the end)
	fields = _perm_fields()
	custom_parents = set(frappe.get_all("Custom DocPerm", pluck="parent", distinct=True))
	touched = set()
	for row in _effective_rows(source_role):
		if row.parent not in custom_parents:
			# the DocType still uses its standard rules: copy them all to custom first
			for std in frappe.get_all("DocPerm", filters={"parent": row.parent, "parenttype": "DocType"}, fields=["*"], order_by="idx"):
				_insert_perm(fields, std, std.role)
			custom_parents.add(row.parent)
		_insert_perm(fields, row, new_role)
		touched.add(row.parent)

	summary = {"role": new_role, "doctypes": len(touched), "pages": 0, "reports": 0, "workspaces": 0, "users": 0, "profiles": 0}

	# 3. pages and reports
	if cint(copy_pages):
		for kind in ("Page", "Report"):
			summary[kind.lower() + "s"] = _copy_page_or_report_access(kind, source_role, new_role)

	# 4. workspaces
	if cint(copy_workspaces):
		for ws in frappe.get_all("Has Role", filters={"parenttype": "Workspace", "role": source_role}, pluck="parent"):
			_add_has_role("Workspace", ws, new_role)
			summary["workspaces"] += 1

	# 5. users who have the source role
	if cint(copy_users):
		for user in frappe.get_all("Has Role", filters={"parenttype": "User", "role": source_role}, pluck="parent"):
			if user not in ("Administrator", "Guest"):
				frappe.get_doc("User", user).add_roles(new_role)
				summary["users"] += 1

	# 6. role profiles (this also gives the role to everyone on the profile)
	if cint(copy_profiles):
		for profile in frappe.get_all("Has Role", filters={"parenttype": "Role Profile", "role": source_role}, pluck="parent"):
			doc = frappe.get_doc("Role Profile", profile)
			doc.append("roles", {"role": new_role})
			doc.save(ignore_permissions=True)
			summary["profiles"] += 1

	role.add_comment("Comment", _("Duplicated from {0}: {1} DocTypes.").format(source_role, len(touched)))
	frappe.clear_cache()
	return summary


def _insert_perm(fields, source, role):
	doc = frappe.new_doc("Custom DocPerm")
	doc.update({k: source.get(k) for k in fields})
	doc.update({"parent": source.parent, "parenttype": "DocType", "parentfield": "permissions", "role": role, "idx": source.get("idx") or 0})
	doc.db_insert()


def _add_has_role(parenttype, parent, role):
	if frappe.db.exists("Has Role", {"parenttype": parenttype, "parent": parent, "role": role}):
		return
	idx = (frappe.db.sql("select max(idx) from `tabHas Role` where parenttype=%s and parent=%s", (parenttype, parent))[0][0] or 0) + 1
	frappe.get_doc({"doctype": "Has Role", "parenttype": parenttype, "parent": parent, "parentfield": "roles", "role": role, "idx": idx}).db_insert()


def _copy_page_or_report_access(kind, source_role, new_role):
	"""Pages and reports keep extra roles in Custom Role, which overrides the
	standard list. Add the new role there, creating the Custom Role if needed."""
	field = kind.lower()
	count = 0
	custom = {c[field]: c.name for c in frappe.get_all("Custom Role", filters={field: ["is", "set"]}, fields=["name", field])}
	names = set(frappe.get_all("Has Role", filters={"parenttype": "Custom Role", "role": source_role}, pluck="parent"))
	targets = [page for page, cr in custom.items() if cr in names]
	targets += [p for p in frappe.get_all("Has Role", filters={"parenttype": kind, "role": source_role}, pluck="parent") if p not in custom]

	for name in set(targets):
		if name in custom:
			_add_has_role("Custom Role", custom[name], new_role)
		else:
			roles = frappe.get_all("Has Role", filters={"parenttype": kind, "parent": name}, pluck="role")
			doc = {"doctype": "Custom Role", field: name, "roles": [{"role": r} for r in roles + [new_role]]}
			if kind == "Report":
				doc["ref_doctype"] = frappe.db.get_value("Report", name, "ref_doctype")
			frappe.get_doc(doc).insert(ignore_permissions=True)
		count += 1
	return count


@frappe.whitelist()
def role_summary(role):
	"""Counts shown in the Duplicate dialog before anything is created."""
	frappe.only_for("System Manager")
	rows = _effective_rows(role)
	return {
		"doctypes": len({r.parent for r in rows}),
		"users": frappe.db.count("Has Role", {"parenttype": "User", "role": role}),
		"workspaces": frappe.db.count("Has Role", {"parenttype": "Workspace", "role": role}),
		"profiles": frappe.db.count("Has Role", {"parenttype": "Role Profile", "role": role}),
	}


@frappe.whitelist()
def compare_roles(role_a, role_b):
	"""Which rights differ between two roles, DocType by DocType."""
	frappe.only_for("System Manager")
	rights = ["read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export", "import", "print", "email", "share"]

	def table(role):
		out = {}
		for r in _effective_rows(role):
			if cint(r.permlevel) == 0:
				have = out.setdefault(r.parent, set())
				have.update(k for k in rights if cint(r.get(k)))
		return out

	a, b = table(role_a), table(role_b)
	diff = []
	for dt in sorted(set(a) | set(b)):
		only_a, only_b = sorted(a.get(dt, set()) - b.get(dt, set())), sorted(b.get(dt, set()) - a.get(dt, set()))
		if only_a or only_b:
			diff.append({"doctype": dt, "only_a": only_a, "only_b": only_b, "missing": "a" if dt not in a else ("b" if dt not in b else "")})
	return {"diff": diff, "same": len(set(a) & set(b)) - len([d for d in diff if not d["missing"]]), "a": len(a), "b": len(b)}
