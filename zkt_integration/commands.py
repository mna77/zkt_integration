import click
import frappe
from frappe.commands import get_site, pass_context


def _connect(context):
	frappe.init(site=get_site(context))
	frappe.connect()


@click.command("zkt-sync")
@click.option("--force", is_flag=True, help="Ignore each device's wait time")
@click.option("--device", default=None, help="Read only this device")
@pass_context
def zkt_sync(context, force=False, device=None):
	"""Read the biometric devices now and write Employee Checkins."""
	_connect(context)
	try:
		frappe.set_user("Administrator")
		from zkt_integration.sync import collect_now

		result = collect_now(force=int(force), device_id=device)
		frappe.db.commit()
		for line in result.get("lines") or []:
			click.echo(line)
		click.echo(f"Added {result['totals']['added']} check-ins in {result['took_seconds']} s.")
	finally:
		frappe.destroy()


@click.command("zkt-status")
@pass_context
def zkt_status(context):
	"""Show each device and the last sync."""
	_connect(context)
	try:
		s = frappe.get_doc("ZKT Settings")
		click.echo(f"Automatic sync: {'on' if s.auto_sync else 'off'}, every {s.sync_interval} min, last {s.last_auto_sync or '-'}")
		for d in s.get("devices") or []:
			state = "enabled" if d.enabled else "disabled"
			click.echo(f"  {d.device_id:<18} {d.ip}:{d.port or 4370:<6} {state:<9} last read {d.last_run or '-'}  {d.last_status or ''}")
	finally:
		frappe.destroy()


commands = [zkt_sync, zkt_status]
