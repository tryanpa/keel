"""Bell schedules: which class is meeting right now.

A schedule is {"name", "days_of_week": ["Monday", ...], "override_dates": ["2026-11-06", ...], "passing_minutes": 5,
"periods": {"1": {"name": "Period 1", "start": "08:20", "end": "09:10"}, ...}} (the CATSv3 format, all in one file).
A date listed in override_dates wins over the day of the week. A day that matches nothing has no classes.
"""
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional

from .roster import normalize_period, period_sort_key

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@dataclass(frozen=True)
class ClassTime:
    """One class on one day."""
    period: str
    label: str
    opens: datetime    # students may check in from here (start minus passing time)
    start: datetime
    end: datetime

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60


def _time(value, what: str) -> str:
    try:
        return datetime.strptime(str(value).strip(), "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValueError(f"{what}: times must look like 08:20")


def clean_schedules(data) -> List[dict]:
    """Check a list of schedules and return it in standard form. Raises ValueError with a message for the teacher."""
    if not isinstance(data, list):
        raise ValueError("Expected a list of schedules")
    out, names, day_owner, date_owner = [], set(), {}, {}
    for raw in data:
        if not isinstance(raw, dict):
            raise ValueError("Expected a list of schedules")
        name = " ".join(str(raw.get("name") or "").split())
        if not name:
            raise ValueError("Every schedule needs a name")
        if name.lower() in names:
            raise ValueError(f"Two schedules are named {name}")
        names.add(name.lower())
        days = []
        for d in raw.get("days_of_week") or []:
            day = str(d).strip().capitalize()
            if day not in DAYS:
                raise ValueError(f"{name}: {d} is not a day of the week")
            if day_owner.setdefault(day, name) != name:
                raise ValueError(f"{day} is on both {day_owner[day]} and {name}. A day can only follow one schedule.")
            if day not in days:
                days.append(day)
        dates = set()
        for d in raw.get("override_dates") or []:
            try:
                iso = date.fromisoformat(str(d)).isoformat()
            except ValueError:
                raise ValueError(f"{name}: {d} is not a date (YYYY-MM-DD)")
            if date_owner.setdefault(iso, name) != name:
                raise ValueError(f"{iso} is on both {date_owner[iso]} and {name}. A date can only follow one schedule.")
            dates.add(iso)
        try:
            passing = int(raw.get("passing_minutes", 5))
        except (TypeError, ValueError):
            raise ValueError(f"{name}: passing time must be a whole number of minutes")
        if not 0 <= passing <= 60:
            raise ValueError(f"{name}: passing time must be 0 to 60 minutes")
        periods = {}
        for key, p in (raw.get("periods") or {}).items():
            k = normalize_period(str(key))
            if not k or not isinstance(p, dict):
                raise ValueError(f"{name}: every class needs a period")
            if k in periods:
                raise ValueError(f"{name}: period {k} is listed twice")
            start, end = _time(p.get("start"), f"{name}, period {k}"), _time(p.get("end"), f"{name}, period {k}")
            if end <= start:
                raise ValueError(f"{name}, period {k}: the end is not after the start")
            periods[k] = {"name": str(p.get("name") or f"Period {k}").strip(), "start": start, "end": end}
        if not periods:
            raise ValueError(f"{name}: add at least one class")
        out.append({"name": name, "days_of_week": sorted(days, key=DAYS.index), "override_dates": sorted(dates),
                    "passing_minutes": passing,
                    "periods": dict(sorted(periods.items(), key=lambda kv: (kv[1]["start"], period_sort_key(kv[0]))))})
    return out


class Schedules:
    def __init__(self, path: Optional[Path] = None, items: Optional[list] = None):
        self.path = path
        if items is None:
            items = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else []
        self.items = clean_schedules(items)

    def replace(self, items: list) -> None:
        self.items = clean_schedules(items)
        if self.path:
            tmp = self.path.with_suffix(".tmp")          # never leave a half-written file behind
            tmp.write_text(json.dumps(self.items, indent=1), encoding="utf-8")
            tmp.replace(self.path)

    def for_day(self, day: date) -> Optional[dict]:
        iso, weekday = day.isoformat(), DAYS[day.weekday()]
        return (next((s for s in self.items if iso in s["override_dates"]), None)
                or next((s for s in self.items if weekday in s["days_of_week"]), None))

    def classes(self, day: date) -> List[ClassTime]:
        """The day's classes in time order."""
        sched = self.for_day(day)
        if not sched:
            return []
        at = lambda hhmm: datetime.combine(day, datetime.strptime(hhmm, "%H:%M").time())
        passing = timedelta(minutes=sched["passing_minutes"])
        return [ClassTime(k, p["name"], at(p["start"]) - passing, at(p["start"]), at(p["end"]))
                for k, p in sched["periods"].items()]

    def meeting(self, now: datetime) -> List[ClassTime]:
        """Classes students can check in to at this minute (passing time through the end of class),
        closest start first."""
        minute = now.replace(second=0, microsecond=0)
        return sorted((c for c in self.classes(now.date()) if c.opens <= minute <= c.end),
                      key=lambda c: abs((minute - c.start).total_seconds()))
