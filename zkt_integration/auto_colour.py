"""Which colour the desk should have at a given moment.

No database and no Frappe here: settings go in, a colour comes out. The same
settings and the same moment always give the same answer, so every user on
every device sees the same colour without anything being stored or scheduled.

Order of precedence: a special day, then the chosen pattern, then the fixed
colour from the Colour tab.
"""

import functools
import math
import random
import re
from datetime import date, datetime, time, timedelta

COLOURS = {
	"Red": "#e03636",
	"Rose": "#e11d48",
	"Pink": "#db2777",
	"Fuchsia": "#c026d3",
	"Purple": "#9333ea",
	"Violet": "#7c3aed",
	"Indigo": "#4f46e5",
	"Blue": "#2563eb",
	"Sky": "#0284c7",
	"Cyan": "#0891b2",
	"Teal": "#0d9488",
	"Emerald": "#059669",
	"Green": "#16a34a",
	"Lime": "#65a30d",
	"Yellow": "#ca8a04",
	"Amber": "#d97706",
	"Orange": "#ea580c",
	"Brown": "#92400e",
	"Stone": "#78716c",
	"Slate": "#475569",
	"Grey": "#525252",
}

SETS = {
	"All Colours": list(COLOURS),
	"Warm": ["Red", "Rose", "Pink", "Orange", "Amber", "Yellow", "Brown"],
	"Cool": ["Violet", "Indigo", "Blue", "Sky", "Cyan", "Teal", "Emerald"],
	"Nature": ["Emerald", "Green", "Lime", "Teal", "Yellow", "Brown", "Stone"],
	"Jewel": ["Rose", "Fuchsia", "Purple", "Indigo", "Blue", "Teal", "Emerald"],
	"Calm": ["Slate", "Sky", "Teal", "Stone", "Indigo", "Emerald", "Grey"],
}
OWN_SET = "My Own Selection"
ENDLESS = "Endless (a new colour every time)"

ROTATE, WEEKDAY, CLOCK, MONTH = "Rotate Through Colours", "By Day of the Week", "By Time of Day", "By Month"
IN_ORDER, SHUFFLED, CONTRAST = "In Order", "Shuffled, No Repeats", "Strong Contrast Each Time"

HOURS = {"Hour": 1, "4 Hours": 4, "12 Hours": 12}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = [
	"january", "february", "march", "april", "may", "june",
	"july", "august", "september", "october", "november", "december",
]  # fmt: skip

HEX = re.compile(r"#(?:[0-9a-fA-F]{3}){1,2}")
GOLDEN_ANGLE = 137.50776405
WEEKENDS = {"Saturday and Sunday": (5, 6), "Friday and Saturday": (4, 5), "Sunday": (6,), "Friday": (4,)}


# ---------------------------------------------------------------- small helpers
def as_date(value):
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date) or not value:
		return value or None
	return date.fromisoformat(str(value)[:10])


def as_time(value, default=time(0)):
	if value in (None, ""):
		return default
	if isinstance(value, time):
		return value
	if isinstance(value, timedelta):
		return (datetime.min + value).time()
	parts = [int(float(p)) for p in str(value).split(":")] + [0, 0]
	return time(parts[0] % 24, parts[1], min(parts[2], 59))


def truthy(value):
	return str(value or 0) not in ("0", "", "None", "False")


def endless_hex(index):
	"""A fresh hue each step. The golden angle never lands on a used hue, and
	OKLCH keeps every result equally strong, which plain HSL does not."""
	hue = math.radians((index * GOLDEN_ANGLE + 20) % 360)
	lightness, chroma = 0.55, 0.17
	while True:
		a, b = chroma * math.cos(hue), chroma * math.sin(hue)
		l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
		m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
		s = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
		rgb = (
			4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
			-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
			-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
		)
		if all(-0.0005 <= c <= 1.0005 for c in rgb) or chroma < 0.02:
			break
		chroma -= 0.005  # outside what a screen can show: soften until it fits
	out = []
	for c in rgb:
		c = min(1, max(0, c))
		out.append(round(255 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)))
	return "#{:02x}{:02x}{:02x}".format(*out)


def parse_own(text):
	"""'Teal, #123456' -> [(name, hex)], and the parts that are neither."""
	good, bad = [], []
	for part in re.split(r"[,\n]+", text or ""):
		part = part.strip()
		if not part:
			continue
		if part in COLOURS:
			good.append((part, COLOURS[part]))
		elif HEX.fullmatch(part):
			good.append((part.lower(), part.lower()))
		else:
			bad.append(part)
	return list(dict.fromkeys(good)), bad


def _distance(one, two):
	"""How different two hex colours look ("redmean", good enough for ordering)."""
	(r1, g1, b1), (r2, g2, b2) = (_rgb(one), _rgb(two))
	red = (r1 + r2) / 2
	return (2 + red / 256) * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2 + (2 + (255 - red) / 256) * (b1 - b2) ** 2


def _rgb(code):
	raw = code.lstrip("#")
	raw = "".join(c * 2 for c in raw) if len(raw) == 3 else raw
	return tuple(int(raw[i : i + 2], 16) for i in (0, 2, 4))


@functools.lru_cache(maxsize=32)
def contrast_order(pool):
	"""The order whose most similar pair of neighbours is as different as possible.

	Trying a few hundred fixed shuffles gets close to the best order, and being
	fixed they give the same result on every server process.
	"""

	def weakest(order):
		return min(_distance(a[1], b[1]) for a, b in zip(order, order[1:] + order[:1]))

	if len(pool) < 4:
		return list(pool)
	dice = random.Random("zkt-contrast")
	return max((dice.sample(pool, len(pool)) for _ in range(600)), key=weakest)


# ---------------------------------------------------------------- the plan
class Plan:
	"""`s` is anything with .get(): the settings document, or a plain dict."""

	def __init__(self, s):
		self.s = s
		self.on = truthy(s.get("auto_enabled"))
		self.mode = s.get("auto_mode") or ROTATE
		self.every = s.get("rotate_every") or "Day"
		self.change_at = as_time(s.get("change_at"))
		self.anchor = as_date(s.get("rotation_start")) or date(2026, 1, 1)
		self.skip = int(s.get("rotation_skip") or 0)
		self.order = s.get("rotation_order") or CONTRAST
		self.set_name = s.get("colour_set") or "All Colours"
		self.special = list(s.get("special_days") or [])
		self.slots = sorted(
			(as_time(r.get("from_time")), self.pick(r)) for r in (s.get("time_slots") or []) if self.pick(r)
		)
		self.weekend = self.pick(s, "weekend_colour")
		self.days_off = WEEKENDS.get(s.get("weekend_days") or "Saturday and Sunday", (5, 6))
		self.dark = truthy(s.get("auto_dark"))
		self.dark_from, self.dark_to = as_time(s.get("dark_from"), time(19)), as_time(s.get("dark_to"), time(6))
		self.pool = self._pool()

	# -------------------------------------------------- colours
	@staticmethod
	def pick(row, field="colour"):
		name = row.get(field)
		if name == "Custom":
			custom = row.get("custom_colour") or ""
			return ("Custom", custom) if HEX.fullmatch(custom) else None
		return (name, COLOURS[name]) if name in COLOURS else None

	@property
	def fixed(self):
		return self.pick(self.s) or ("Red", COLOURS["Red"])

	def _pool(self):
		if self.set_name == ENDLESS:
			return None
		if self.set_name == OWN_SET:
			pool = parse_own(self.s.get("own_colours"))[0] or [self.fixed]
		else:
			pool = [(n, COLOURS[n]) for n in SETS.get(self.set_name) or SETS["All Colours"]]
		return contrast_order(tuple(pool)) if self.order == CONTRAST else pool

	# -------------------------------------------------- rotation
	def index(self, at):
		"""How many changes since the rotation started."""
		if self.every in HOURS:
			whole = datetime.combine(at.date(), time(at.hour)) - datetime.combine(self.anchor, time(0))
			return int(whole.total_seconds() // 3600) // HOURS[self.every] + self.skip
		day = (at - timedelta(hours=self.change_at.hour, minutes=self.change_at.minute)).date()
		if self.every == "Week":
			monday = self.anchor - timedelta(days=self.anchor.weekday())
			return (day - monday).days // 7 + self.skip
		if self.every == "Month":
			return (day.year - self.anchor.year) * 12 + day.month - self.anchor.month + self.skip
		return (day - self.anchor).days + self.skip

	def _deck(self, cycle):
		"""Every colour once, in an order of its own for each pass through the set."""

		def shuffled(c):
			return random.Random(f"zkt:{self.anchor}:{c}").sample(self.pool, len(self.pool))

		deck = shuffled(cycle)
		if deck[0] == shuffled(cycle - 1)[-1]:  # the same colour would show twice running
			deck[0], deck[1] = deck[1], deck[0]
		return deck

	def rotation(self, at):
		i = self.index(at)
		if self.pool is None:
			code = endless_hex(i)
			return code, code, f"#{i + 1}"
		n = len(self.pool)
		place = i % n
		if self.order == SHUFFLED and n > 2:
			colour = self._deck(i // n)[place]
		else:
			colour = self.pool[place]
		return (*colour, f"{place + 1} / {n}")

	# -------------------------------------------------- special days
	def occasion(self, day):
		for row in self.special:
			start, end = as_date(row.get("from_date")), as_date(row.get("to_date"))
			colour = self.pick(row)
			if not start or not colour:
				continue
			end = end or start
			if truthy(row.get("every_year")):
				today, first, last = ((d.month, d.day) for d in (day, start, end))
				hit = first <= today <= last if first <= last else today >= first or today <= last
			else:
				hit = start <= day <= end
			if hit:
				return row, colour
		return None

	# -------------------------------------------------- the answer
	def at(self, moment):
		"""{name, hex, why, label, dark} for one local moment."""
		out = {"label": "", "dark": self._is_dark(moment.time())}
		if not self.on:
			name, code = self.fixed
			return {**out, "name": name, "hex": code, "why": ""}

		found = self.occasion(moment.date())
		if found:
			row, (name, code) = found
			label = row.get("occasion") if truthy(row.get("show_label")) else ""
			return {**out, "name": name, "hex": code, "why": row.get("occasion") or "", "label": label or ""}

		if self.weekend and moment.weekday() in self.days_off:
			name, code = self.weekend
			return {**out, "name": name, "hex": code, "why": "Weekend"}

		if self.mode == ROTATE:
			name, code, why = self.rotation(moment)
		else:
			picked, why = None, ""
			if self.mode == WEEKDAY:
				key = WEEKDAYS[moment.weekday()]
				picked, why = self.pick(self.s, key), key.title()
			elif self.mode == MONTH:
				key = MONTHS[moment.month - 1]
				picked, why = self.pick(self.s, key), key.title()
			elif self.mode == CLOCK and self.slots:
				start, picked = next((x for x in reversed(self.slots) if x[0] <= moment.time()), self.slots[-1])
				why = f"{start:%H:%M}"
			name, code = picked or self.fixed
		return {**out, "name": name, "hex": code, "why": why}

	def _is_dark(self, now):
		if not (self.on and self.dark) or self.dark_from == self.dark_to:
			return None  # leave the theme to the user
		if self.dark_from < self.dark_to:
			return int(self.dark_from <= now < self.dark_to)
		return int(now >= self.dark_from or now < self.dark_to)

	def _turning_points(self):
		"""Times of day at which the answer can change."""
		points = {time(0)}
		if self.mode == ROTATE:
			points |= {time(h) for h in range(0, 24, HOURS[self.every])} if self.every in HOURS else {self.change_at}
		elif self.mode == CLOCK:
			points |= {start for start, _c in self.slots}
		if self.dark:
			points |= {self.dark_from, self.dark_to}
		return sorted(points)

	def segments(self, start, days):
		"""Every change from `start` for `days` days: [(datetime, answer)]."""
		out = [(start, self.at(start))]
		if not self.on:
			return out
		points = self._turning_points()
		for offset in range(days + 1):
			for point in points:
				moment = datetime.combine(start.date() + timedelta(days=offset), point)
				if moment <= start or moment > start + timedelta(days=days):
					continue
				answer, last = self.at(moment), out[-1][1]
				if any(answer[k] != last[k] for k in ("hex", "label", "dark", "why")):
					out.append((moment, answer))
		return out
