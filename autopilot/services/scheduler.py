"""Schedule model and the timing rules that decide when a schedule is due.

This replaces hand-written startup batch files: a *startup* schedule with
weekdays Mon-Fri and an active window of 10:45-12:15 behaves exactly like the
original ``zoom-startup-check.bat``.
"""
from __future__ import annotations

import datetime as dt
import json
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional

from .. import compat, paths
from .storage import _atomic_write

KINDS = [
    ("startup", f"At {compat.OS_NAME} startup / login"),
    ("once", "Once, at a specific date and time"),
    ("daily", "Every day"),
    ("weekly", "On selected days of the week"),
    ("interval", "Repeatedly, every N minutes"),
]
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
GRACE_MINUTES = 10           # a run is still started if the app was busy / asleep this long


@dataclass
class Schedule:
    id: str = field(default_factory=lambda: "sc_" + uuid.uuid4().hex[:10])
    workflow_id: str = ""
    name: str = ""
    enabled: bool = True
    kind: str = "weekly"
    date: str = ""                       # YYYY-MM-DD for "once"
    time: str = "09:00"                  # HH:MM
    days: List[int] = field(default_factory=lambda: [0, 1, 2, 3, 4])   # Mon=0
    interval_minutes: int = 30
    window_enabled: bool = False
    window_start: str = "09:00"
    window_end: str = "17:00"
    startup_delay: int = 30              # seconds after login
    last_run: float = 0.0
    last_status: str = ""

    @classmethod
    def from_dict(cls, d) -> "Schedule":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)


def _hm(text: str) -> dt.time:
    try:
        h, m = text.split(":")[:2]
        return dt.time(int(h) % 24, int(m) % 60)
    except Exception:
        return dt.time(0, 0)


def in_window(s: Schedule, now: dt.datetime) -> bool:
    if not s.window_enabled:
        return True
    start, end, t = _hm(s.window_start), _hm(s.window_end), now.time()
    if start <= end:
        return start <= t <= end
    return t >= start or t <= end          # window crossing midnight


def day_allowed(s: Schedule, now: dt.datetime) -> bool:
    if s.kind == "daily":
        return True
    return now.weekday() in (s.days or [])


def is_due(s: Schedule, now: Optional[dt.datetime] = None) -> bool:
    """Timer-driven check (not used for startup schedules)."""
    if not s.enabled or s.kind == "startup":
        return False
    now = now or dt.datetime.now()
    last = dt.datetime.fromtimestamp(s.last_run) if s.last_run else None
    grace = dt.timedelta(minutes=GRACE_MINUTES)

    if s.kind == "once":
        try:
            target = dt.datetime.combine(dt.date.fromisoformat(s.date), _hm(s.time))
        except ValueError:
            return False
        return (last is None or last < target) and target <= now <= target + grace

    if s.kind in ("daily", "weekly"):
        if not day_allowed(s, now):
            return False
        target = dt.datetime.combine(now.date(), _hm(s.time))
        return target <= now <= target + grace and (last is None or last < target)

    if s.kind == "interval":
        if not day_allowed(s, now) or not in_window(s, now):
            return False
        if last is None:
            return True
        return (now - last).total_seconds() >= max(1, s.interval_minutes) * 60
    return False


def startup_allowed(s: Schedule, now: Optional[dt.datetime] = None) -> bool:
    """Should a startup schedule fire for a launch happening now?"""
    now = now or dt.datetime.now()
    return s.enabled and s.kind == "startup" and now.weekday() in (s.days or []) and in_window(s, now)


def next_run(s: Schedule, now: Optional[dt.datetime] = None) -> Optional[dt.datetime]:
    now = now or dt.datetime.now()
    if not s.enabled:
        return None
    if s.kind == "once":
        try:
            target = dt.datetime.combine(dt.date.fromisoformat(s.date), _hm(s.time))
        except ValueError:
            return None
        return target if target >= now - dt.timedelta(minutes=GRACE_MINUTES) and \
            (not s.last_run or dt.datetime.fromtimestamp(s.last_run) < target) else None
    if s.kind in ("daily", "weekly"):
        for i in range(0, 8):
            d = now.date() + dt.timedelta(days=i)
            cand = dt.datetime.combine(d, _hm(s.time))
            if cand < now:
                continue
            if s.kind == "daily" or d.weekday() in s.days:
                return cand
        return None
    if s.kind == "interval":
        base = dt.datetime.fromtimestamp(s.last_run) + dt.timedelta(minutes=s.interval_minutes) \
            if s.last_run else now
        cand = max(base, now)
        for _ in range(0, 8 * 24 * 12):
            if (s.kind == "interval" and cand.weekday() in s.days) and in_window(s, cand):
                return cand
            cand += dt.timedelta(minutes=5)
            if s.window_enabled and not in_window(s, cand):
                # jump to next window start
                ws = dt.datetime.combine(cand.date(), _hm(s.window_start))
                cand = ws if ws > cand else ws + dt.timedelta(days=1)
        return None
    return None


def describe(s: Schedule) -> str:
    days = s.days or []
    if sorted(days) == [0, 1, 2, 3, 4]:
        dtext = "weekdays"
    elif sorted(days) == [5, 6]:
        dtext = "weekends"
    elif len(days) == 7:
        dtext = "every day"
    else:
        dtext = ", ".join(DAY_NAMES[d] for d in sorted(days)) or "no days"
    window = f", between {s.window_start}–{s.window_end}" if s.window_enabled else ""
    if s.kind == "startup":
        return f"At login on {dtext}{window}" + (f" (after {s.startup_delay}s)" if s.startup_delay else "")
    if s.kind == "once":
        return f"Once on {s.date} at {s.time}"
    if s.kind == "daily":
        return f"Every day at {s.time}"
    if s.kind == "weekly":
        return f"{dtext.capitalize()} at {s.time}"
    if s.kind == "interval":
        return f"Every {s.interval_minutes} min on {dtext}{window}"
    return s.kind


class ScheduleStore:
    def __init__(self, path: Path = None):
        self.path = Path(path or paths.SCHEDULES_FILE)
        self.items: List[Schedule] = []
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [Schedule.from_dict(d) for d in raw]
        except Exception:
            self.items = []

    def save(self) -> None:
        _atomic_write(self.path, json.dumps([asdict(s) for s in self.items], indent=2))

    def get(self, sid: str) -> Optional[Schedule]:
        return next((s for s in self.items if s.id == sid), None)

    def upsert(self, s: Schedule) -> None:
        for i, cur in enumerate(self.items):
            if cur.id == s.id:
                self.items[i] = s
                break
        else:
            self.items.append(s)
        self.save()

    def delete(self, sid: str) -> None:
        self.items = [s for s in self.items if s.id != sid]
        self.save()

    def for_workflow(self, wf_id: str) -> List[Schedule]:
        return [s for s in self.items if s.workflow_id == wf_id]

    def remove_workflow(self, wf_id: str) -> None:
        self.items = [s for s in self.items if s.workflow_id != wf_id]
        self.save()

    def has_startup(self) -> bool:
        return any(s.enabled and s.kind == "startup" for s in self.items)
