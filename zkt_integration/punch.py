"""Deciding whether a punch is an arrival or a departure.

Nothing here touches the database or a device: a punch goes in, a direction
comes out, so the rules can be tested on their own.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

NO_OPINION = 255

ARRIVAL = "IN"
DEPARTURE = "OUT"
UNMARKED = ""  # store the punch, leave the direction to the Shift Type
REPEAT = "REPEAT"  # the same finger twice; do not store it

# Values of the device row's "In or Out" setting.
FOLLOW_THE_DEVICE = "AUTO"
ALWAYS_ARRIVAL = "IN"
ALWAYS_DEPARTURE = "OUT"
NEVER_MARK = "None"


def parse_codes(text, fallback):
	"""'0, 4' -> frozenset({0, 4}). Bad input falls back to the defaults."""
	try:
		codes = frozenset(int(part) for part in str(text or "").replace(";", ",").split(",") if part.strip())
	except ValueError:
		codes = frozenset()
	return codes or frozenset(fallback)


@dataclass(frozen=True)
class Punch:
	"""One press of a finger, as the machine recorded it."""

	user_id: str
	at: datetime
	state: int = NO_OPINION

	@classmethod
	def from_device_record(cls, record, offset_minutes=0):
		at = record["timestamp"]
		if offset_minutes:
			at = at + timedelta(minutes=offset_minutes)
		state = record.get("punch", NO_OPINION)
		return cls(user_id=str(record["user_id"]).strip(), at=at, state=NO_OPINION if state is None else state)


@dataclass(frozen=True)
class Reading:
	"""The last thing already known about a person: when, and which way."""

	at: datetime
	direction: str


@dataclass(frozen=True)
class Rules:
	"""The settings that shape every decision. Built once per run."""

	repeat_window: timedelta = timedelta(minutes=2)
	open_shift_limit: timedelta = timedelta(hours=14)
	arrival_codes: frozenset = frozenset({0, 4})
	departure_codes: frozenset = frozenset({1, 5})
	new_day_starts_in: bool = False

	@classmethod
	def from_settings(cls, settings):
		return cls(
			repeat_window=timedelta(minutes=max(0, int(settings.get("repeat_window") or 0))),
			open_shift_limit=timedelta(hours=max(1, int(settings.get("open_shift_limit") or 14))),
			arrival_codes=parse_codes(settings.get("in_codes"), {0, 4}),
			departure_codes=parse_codes(settings.get("out_codes"), {1, 5}),
			new_day_starts_in=bool(int(settings.get("new_day_starts_in") or 0)),
		)


class DirectionRule:
	"""Turns a punch into IN, OUT, nothing, or REPEAT.

	A machine that reports its own direction is believed. Otherwise arrivals
	and departures take turns per person, with two guards: a press repeated
	within the repeat window is one event, and an arrival older than the open
	shift limit was never closed, so the next punch starts a fresh day.
	"""

	def __init__(self, mode=FOLLOW_THE_DEVICE, rules=None):
		self.mode = mode or FOLLOW_THE_DEVICE
		self.rules = rules or Rules()

	def decide(self, punch: Punch, previous: Reading | None) -> str:
		# A repeated press is dropped whatever the device setting says.
		if previous is not None and punch.at - previous.at <= self.rules.repeat_window:
			return REPEAT

		if self.mode == ALWAYS_ARRIVAL:
			return ARRIVAL
		if self.mode == ALWAYS_DEPARTURE:
			return DEPARTURE
		if self.mode == NEVER_MARK:
			return UNMARKED

		if punch.state in self.rules.arrival_codes:
			return ARRIVAL
		if punch.state in self.rules.departure_codes:
			return DEPARTURE
		return self._infer(punch, previous)

	def _infer(self, punch, previous):
		if previous is None or previous.direction != ARRIVAL:
			return ARRIVAL
		if self.rules.new_day_starts_in and punch.at.date() != previous.at.date():
			return ARRIVAL
		if punch.at - previous.at > self.rules.open_shift_limit:
			return ARRIVAL  # yesterday was never closed; start today cleanly
		return DEPARTURE


@dataclass
class Tally:
	"""How one device's run went, in numbers."""

	arrivals: int = 0
	departures: int = 0
	unmarked: int = 0
	already_known: int = 0
	repeats: int = 0
	rejected: int = 0
	skipped: int = 0

	def count(self, direction):
		if direction == ARRIVAL:
			self.arrivals += 1
		elif direction == DEPARTURE:
			self.departures += 1
		else:
			self.unmarked += 1

	@property
	def stored(self):
		return self.arrivals + self.departures + self.unmarked

	def describe(self, device_name, considered):
		parts = [
			f"{device_name}: {considered} punches to check",
			f"{self.already_known} already recorded",
			f"{self.arrivals} IN and {self.departures} OUT added",
		]
		if self.unmarked:
			parts.append(f"{self.unmarked} added without a direction")
		if self.repeats:
			parts.append(f"{self.repeats} repeated presses ignored")
		if self.skipped:
			parts.append(f"{self.skipped} outside the date limits")
		if self.rejected:
			parts.append(f"{self.rejected} refused")
		return ", ".join(parts)
