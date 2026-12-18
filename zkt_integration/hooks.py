app_name = "zkt_integration"
app_title = "ZKT Integration"
app_publisher = "ZKT Integration"
app_description = "ZKTeco biometric attendance, a version 16 sidebar for version 15, automatic desk colours and one-click role duplication"
app_email = ""
app_license = "mit"
app_version = "2.3.1"

add_to_apps_screen = [
	{
		"name": "zkt_integration",
		"logo": "/assets/zkt_integration/images/zkt.svg",
		"title": "ZKT Integration",
		"route": "/app/zkt-hub",
		"has_permission": "zkt_integration.hub.has_app_permission",
	}
]

app_include_js = [
	f"/assets/zkt_integration/js/zkt_integration.js?v={app_version}",
	f"/assets/zkt_integration/js/sidebar.js?v={app_version}",
	f"/assets/zkt_integration/js/desk.js?v={app_version}",
	f"/assets/zkt_integration/js/tables.js?v={app_version}",
]
app_include_css = [
	f"/assets/zkt_integration/css/zkt_integration.css?v={app_version}",
	f"/assets/zkt_integration/css/sidebar.css?v={app_version}",
	f"/assets/zkt_integration/css/tables.css?v={app_version}",
]

doctype_js = {"Role": "public/js/role.js"}
doctype_list_js = {"Role": "public/js/role_list.js"}

extend_bootinfo = [
	"zkt_integration.site_colour.boot",
	"zkt_integration.sidebar.boot",
	"zkt_integration.desk_options.boot",
]

# "Only the Administrator Edits Workspaces" is enforced here, not only hidden in the page.
_WS = "frappe.desk.doctype.workspace.workspace"
override_whitelisted_methods = {
	f"{_WS}.{name}": f"zkt_integration.desk_options.{name}"
	for name in (
		"new_page", "save_page", "update_page", "hide_page", "unhide_page", "duplicate_page", "delete_page", "sort_pages",
	)  # fmt: skip
}
doc_events = {
	"Workspace": {
		"validate": "zkt_integration.desk_options.workspace_changed",
		"on_trash": "zkt_integration.desk_options.workspace_changed",
	}
}

before_install = "zkt_integration.install.before_install"
after_install = "zkt_integration.install.after_install"
after_app_install = "zkt_integration.install.fit_workspace"
after_migrate = ["zkt_integration.install.after_migrate"]
before_uninstall = "zkt_integration.install.before_uninstall"

scheduler_events = {
	"cron": {"*/5 * * * *": ["zkt_integration.sync.scheduled_sync"]},
	"daily": ["zkt_integration.sync.purge_old_log"],
}
