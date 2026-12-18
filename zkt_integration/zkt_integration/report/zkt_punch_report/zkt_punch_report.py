"""First IN, last OUT and hours per employee per day, from Employee Checkin."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate


def execute(filters=None):
	f = frappe._dict(filters or {})
	if not frappe.db.exists("DocType", "Employee Checkin"):
		frappe.throw(_("This report needs the HR app (Employee Checkin)."))
	f.from_date = getdate(f.from_date or add_days(nowdate(), -6))
	f.to_date = getdate(f.to_date or nowdate())

	conditions, values = ["c.time >= %(start)s", "c.time < %(end)s"], {"start": f.from_date, "end": add_days(f.to_date, 1)}
	for key, column in (("employee", "c.employee"), ("department", "e.department"), ("company", "e.company"), ("device", "c.device_id")):
		if f.get(key):
			conditions.append(f"{column} = %({key})s")
			values[key] = f.get(key)

	rows = frappe.db.sql(
		f"""select c.employee, e.employee_name, e.department, c.time, c.log_type, c.device_id
		from `tabEmployee Checkin` c left join `tabEmployee` e on e.name = c.employee
		where {" and ".join(conditions)} order by c.employee, c.time""",
		values,
		as_dict=True,
	)

	days = defaultdict(list)
	for r in rows:
		days[(r.employee, r.time.date())].append(r)

	data, today = [], getdate(nowdate())
	for (employee, day), punches in sorted(days.items(), key=lambda x: (x[0][1], x[0][0]), reverse=True):
		first, last = punches[0], punches[-1]
		hours, opened = 0.0, None
		typed = any(p.log_type for p in punches)
		for p in punches:
			if p.log_type == "IN" and opened is None:
				opened = p.time
			elif p.log_type == "OUT" and opened is not None:
				hours += (p.time - opened).total_seconds() / 3600
				opened = None
		if not typed and len(punches) > 1:
			hours = (last.time - first.time).total_seconds() / 3600
		if day == today and (last.log_type == "IN" or (len(punches) == 1 and not typed)):
			status = "Still In"
		elif len(punches) == 1:
			status = "Single Punch"
		elif typed and (last.log_type == "IN" or opened is not None):
			status = "Missing OUT"
		else:
			status = "Complete"
		if f.get("status") and f.status != status:
			continue
		data.append(
			{
				"date": day,
				"employee": employee,
				"employee_name": first.employee_name,
				"department": first.department,
				"first_in": first.time.strftime("%H:%M"),
				"last_out": last.time.strftime("%H:%M") if len(punches) > 1 else "",
				"punches": len(punches),
				"hours": round(hours, 2),
				"devices": ", ".join(sorted({p.device_id for p in punches if p.device_id})),
				"status": status,
			}
		)

	columns = [
		{"label": _("Date"), "fieldname": "date", "fieldtype": "Date", "width": 100},
		{"label": _("Employee"), "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 130},
		{"label": _("Name"), "fieldname": "employee_name", "fieldtype": "Data", "width": 170},
		{"label": _("Department"), "fieldname": "department", "fieldtype": "Link", "options": "Department", "width": 140},
		{"label": _("First In"), "fieldname": "first_in", "fieldtype": "Data", "width": 80},
		{"label": _("Last Out"), "fieldname": "last_out", "fieldtype": "Data", "width": 80},
		{"label": _("Punches"), "fieldname": "punches", "fieldtype": "Int", "width": 80},
		{"label": _("Hours"), "fieldname": "hours", "fieldtype": "Float", "precision": 2, "width": 80},
		{"label": _("Devices"), "fieldname": "devices", "fieldtype": "Data", "width": 140},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 110},
	]

	people = {d["employee"] for d in data}
	worked = [d["hours"] for d in data if d["hours"]]
	summary = [
		{"label": _("Employees"), "value": len(people), "indicator": "Blue"},
		{"label": _("Employee-Days"), "value": len(data), "indicator": "Blue"},
		{"label": _("Average Hours"), "value": round(sum(worked) / len(worked), 2) if worked else 0, "indicator": "Green", "datatype": "Float"},
		{"label": _("Missing OUT"), "value": sum(1 for d in data if d["status"] == "Missing OUT"), "indicator": "Orange"},
		{"label": _("Single Punch"), "value": sum(1 for d in data if d["status"] == "Single Punch"), "indicator": "Red"},
		{"label": _("Still In Today"), "value": sum(1 for d in data if d["status"] == "Still In"), "indicator": "Green"},
	]

	per_day = defaultdict(set)
	for d in data:
		per_day[d["date"]].add(d["employee"])
	labels = sorted(per_day)
	chart = {
		"data": {"labels": [str(x) for x in labels], "datasets": [{"name": _("Present"), "values": [len(per_day[x]) for x in labels]}]},
		"type": "bar",
		"colors": ["#16a34a"],
		"height": 220,
	}
	return columns, data, None, chart, summary
