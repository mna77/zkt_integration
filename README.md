# ZKT Integration

One app, four jobs:

1. **Biometric attendance** – reads ZKTeco fingerprint / face devices and writes **Employee Checkin** records, marked IN or OUT.
2. **Version 16 sidebar for version 15** – the icon rail, the menu panel, the search box and the flat page header of version 16.
3. **Desk colour** – one fixed colour to mark a test system, or a colour that changes by itself every day.
4. **Duplicate Role** – copies a role with all its permissions under a new name in one click.

Works on version 15 and version 16, light and dark theme, left-to-right and right-to-left. (Version 16 has the sidebar already, so that part stays off there.) Everything is reachable from the **ZKT Integration** workspace and the **ZKT Hub** page.

---

## Install

```bash
bench get-app https://github.com/<your-account>/zkt_integration
bench --site <site> install-app zkt_integration
bench --site <site> migrate
```

On a server that runs as root without sudo, restart with `supervisorctl restart all` instead of `bench restart`.

`pyzk` (the device protocol library) is installed with the app. If it is missing: `bench pip install pyzk`.

The attendance part needs the HR app (Employee Checkin). On a site without it, the sidebar, desk colour and role duplication still work and the hub says attendance is unavailable.

### Tables and lists like version 16 (version 15)

**Site Colour Settings → Tables and Lists**. Version 16 has these built in, so there the app leaves its own versions alone.

**Tables in forms** (for example the items of a Sales Order):
- Any number of columns. When they don't fit, the table scrolls sideways.
- The gear at the end of the heading opens **Configure Columns**, as in version 16: a width in pixels and a **Sticky** tick for each column.
- Drag the edge of a column heading to resize it; double-click it to go back to the usual width.
- The check box, row number and edit button stay in view while the table scrolls.
- Options: show long text in full, striped rows, and the usual, narrowest and widest column widths.

Each user's columns are kept in the same place version 16 uses, so they carry over when you upgrade.

**List views**:
- **List Settings** in a list's menu accepts up to 30 columns instead of 10.
- The list scrolls sideways when the columns don't fit.
- The title column stays in view. Each user can pin more columns with the pin in a column heading, and drag column edges to resize them.
- **Configure Columns** (the gear in the list heading, or the list's menu) sets a width and a Sticky tick for each column, as for tables.
- **Reset Column Widths** is in the list's menu.
- Options: a number of columns for lists that have none chosen, and striped rows.

### If an update seems to change nothing

Check what the site runs: `bench --site your-site.com execute zkt_integration.desk_options.doctor`. It reports an app unzipped one folder too deep, old copies of the browser files, or the older `desk_sidebar` app still installed, with the command that fixes each. `migrate` also refreshes copied browser files by itself.

### Setup Check

**Site Colour Settings → Sidebar** shows a Setup Check: whether the browser has the current files, whether `migrate` is needed, and whether any setting was never saved. **Repair Settings** stores the defaults. Saved values are never changed.

### Updating from 1.0

```bash
cd apps/zkt_integration && git pull && cd ../..
bench --site <site> migrate
bench --site <site> clear-cache
```

Saved settings are kept. The sidebar is switched on by the update; the colour does not start changing until you tell it to. If the separate **Desk Sidebar** app is installed, remove it: `bench --site <site> uninstall-app desk_sidebar`. Until then it stays inactive.

### Moving from the older apps

Install this app **while the old attendance app is still installed**. On install it copies every device (with its communication key), the In/Out setting, wait time, last read time and the shift-type links. While the old app is still present, automatic sync in this app stays paused so the two never read the same device at the same moment. Then remove the old apps:

```bash
bench --site <site> uninstall-app <old attendance app>
bench --site <site> uninstall-app red_background
bench --site <site> uninstall-app duplicate
```

Existing Employee Checkins are not touched.

---

## 1. Biometric attendance

### Set up

1. **ZKT Settings → Devices**: one row per machine – a name (e.g. `front-door`) and its IP address. Save.
2. On each **Employee** fill **Attendance Device ID** with the person's user number on the device (or choose a different match field in the Sync tab).
3. Press **Sync Now**.

The **Device** menu on ZKT Settings (and the buttons on each device card in the hub):

| Button | What it does |
|---|---|
| Test Connection | Model, serial, firmware, MAC, clock drift, users, fingerprints, punches stored and capacity |
| Device Users | Every user on the machine, matched to an Employee; **Link Employee** fills the ID in one click |
| Add Employees to Device | Creates users on the machine for active employees that are not on it yet |
| Set Device Clock | Sets the machine to server time |
| Sync This Device | Reads one machine now |
| Restart Device | Restarts the machine |
| Clear Device Memory | Erases the punches on the machine – you must type its name back |

### Options

**Per device:** enabled, port, In or Out (AUTO / IN / OUT / None), own interval, communication key, branch / location, clock offset in minutes, UDP for older models, latitude and longitude.

**Sync tab:** automatic sync on/off, every 5 / 10 / 15 / 30 / 60 / 120 / 240 minutes, only between two times (can pass midnight), match employees by Attendance Device ID / Employee ID / Employee Number, only active employees, ignore punches before a date, ignore punches dated in the future, connection timeout, lock the device while reading, correct the device clock on every sync, skip auto attendance.

**Punch Rules tab:** repeat-press window, how long an open IN stays open, first punch of each day is IN, which device codes mean IN and OUT.

**Shifts tab:** moves *Last Sync of Checkin* on each Shift Type forward, only when every device linked to it was read.

**Log & Alerts tab:** keep the log for N days, detailed log, notify everyone with a chosen role after N failed syncs in a row.

### How IN and OUT are decided

Every device is read first, then all punches are put in one list in time order, so a person who comes in the front door and leaves by the back has one day. A device that reports its own direction is believed. Otherwise punches alternate IN / OUT per person, with these rules:

- a second press within the repeat window (default 2 minutes) is ignored;
- an IN older than the open-shift limit (default 14 hours) was never closed, so the next punch is a new IN;
- optionally, the first punch of each calendar day is always IN.

Punches already recorded are skipped, so running a sync twice never doubles anything.

### Bench commands

```bash
bench --site <site> zkt-status           # each device and the last sync
bench --site <site> zkt-sync             # read devices that are due
bench --site <site> zkt-sync --force     # read every device now
bench --site <site> zkt-sync --device front-door
```

### ZKT Punch Report

First IN, last OUT, punches, hours worked, devices used and status (Complete / Still In / Missing OUT / Single Punch) per employee per day, with summary cards and a chart. Filters: dates, company, department, employee, device, status.

---

## 2. Sidebar (version 15)

**Site Colour Settings → Sidebar**

| Setting | What it does |
|---|---|
| Style | **Icon Rail and Menu**: an icon per workspace, and beside it the menu of the one you are in. **Single List**: every workspace by name in one column |
| First Visit | Open or collapsed, until the user chooses. Each browser remembers the choice |
| Width | 200 to 320 pixels. Version 16 uses 224 |
| Form Details on the Right | Attachments, assignments and tags on the right, as in version 16 |
| Keep the Version 15 Top Bar | Version 16 has none |

More settings on the same tab: **Workspaces at the Top** (pinned), **Open on Hover When Collapsed** (Single List), **Hide the Scrollbar**, **space between items** (compact to spacious), space below the title, icon and text size, sidebar colour (follow the desk colour, plain or dark), icons on or off, Personal / Public titles, your own title, logo and footer line, workspaces to leave out, and whether Search and Notifications sit in the sidebar.

How to use it:

- **Collapse / open:** click the edge of the sidebar, the round arrow on it, the workspace name at the top, or press **Ctrl+\\**. Clicking the icon of the workspace you are in opens the menu again.
- **Search:** Ctrl+K or Ctrl+G.
- **Edit workspaces:** the Edit button on the workspace page. The version 15 sidebar returns while you edit, because its drag, hide and delete controls are there.
- **Phones and tablets:** the sidebar is a drawer; the top bar stays.

The menu is built from each workspace's own shortcuts and cards, with each user's permissions. Buttons that other apps add to the top bar are moved into the sidebar.

---

## 3. Desk colour

**Site Colour Settings → Colour**: click a swatch, save to apply for everyone.

- 21 colours or **Custom**; strength Very Light, Light, Medium or Strong
- Where: whole desk, sidebar and header, sidebar only, page header only, page background only, or **Choose Parts** (sidebar, page header, page background, forms and cards, inputs and grey buttons, dialogs and menus)
- Main buttons can follow the colour, in a shade that stays readable
- A coloured line under the page header, and the selected sidebar item in the desk colour
- Dark theme: tint too, or leave alone; faint diagonal stripes for colour-blind users

### Automatic

Turn on **Change the Colour Automatically** and choose a pattern:

| Pattern | Options |
|---|---|
| Rotate Through Colours | Change every hour, 4 hours, 12 hours, day, week or month, at a time you choose. Colours: all, warm, cool, nature, jewel, calm, your own selection, or endless new ones. Order: strong contrast each time, shuffled without repeats, or in order |
| By Day of the Week | One colour per weekday |
| By Time of Day | Any number of time slots |
| By Month | One colour per month |

A **weekend colour** can replace the pattern on days off (Saturday and Sunday, Friday and Saturday, Sunday, or Friday). **Special days** win over the pattern and the weekend: one day or several, every year or once, and the occasion can be shown as a label. **Dark theme at night** switches everyone between two times and gives each user their own theme back in the morning.

The form shows the next 14 days before you save. *Next Colour Now* moves the rotation on for everyone.

Nothing runs in the background. The colour is worked out from the date, so all users switch at the same moment (server time), without reloading.

If you use the colour to mark a test system, keep one fixed colour there, or add a label: a colour that changes daily no longer says "this is not live".

### Label and rules

- A label (pill, corner ribbon or top strip) with its own position and colour, which can pulse gently
- A faint **watermark** across every page
- A **notice for everyone** above every page (info, warning, success or danger), with start and end times, an optional link, only for chosen roles if you like, which users can close
- A browser-tab prefix such as `[TEST]` and a coloured tab icon
- When: always, only in developer mode, only when the site address contains a word (e.g. `test`), or except when it does
- For whom: everyone, System Managers only, or everyone except them; only certain roles; never certain users; only between two dates

### Administrator tab

Only the **Administrator** user sees this tab; other System Managers cannot see or change it.

- Hide Help (on by default), Notifications, Search, the setup guides on workspaces, the details column in forms, the filter column in lists, or likes and comment counts in lists
- **Only the Administrator edits workspaces**, enforced by the server
- **Only the Administrator changes these settings**
- One theme for everyone: light, dark or automatic
- Take entries out of the user menu (Session Defaults, View Website, Apps, Reload, Toggle Theme, Toggle Full Width)
- Extra CSS for the desk

---

## 4. Duplicate Role

Open any **Role** → **Duplicate Role**, type the new name, press **Create Role**. Also on the Role list and in the hub.

Copied: every role setting and every DocType permission rule (all permission levels and "only if creator"). Optional: page and report access, workspace access, giving the new role to the same users, adding it to the same role profiles.

Permissions are written the same way the Role Permissions Manager writes them (Custom DocPerm), and page/report access the same way the *Role Permission for Page and Report* tool does (Custom Role), so they survive updates. **Compare With…** shows, DocType by DocType, which rights two roles do not share.

---

## Self-check

```bash
bench --site <site> execute zkt_integration.checks.run
```

Runs 118 checks (fewer on a site without the HR app) against a simulated device (no hardware needed) and rolls everything back.

## Licence

MIT. Icons from [Lucide](https://lucide.dev) (ISC). Includes and extends work by Abbas Raza (ZKTeco attendance), ALYF GmbH (desk background colour) and sammish (role duplication).
