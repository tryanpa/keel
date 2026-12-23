"""Attendance: who checked in, when, and whether they were on time (from CATSv3).

Lives in the same SQLite file as the trip log. `checkins` has one row per student per class per day. `rolls` remembers
who was on the roster for that class that day, so changing the roster later doesn't rewrite old absences.
Students are keyed the same way as in the pass bank. This is a memory aid for the teacher, not the official roll.
"""
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional

from .bank import skey
from .db import TripLog
from .roster import period_sort_key
from .schedule import ClassTime, Schedules

SCHEMA = """
CREATE TABLE IF NOT EXISTS checkins(
  day TEXT NOT NULL, period TEXT NOT NULL, skey TEXT NOT NULL, at REAL, status TEXT NOT NULL,
  method TEXT NOT NULL DEFAULT 'scan', PRIMARY KEY(day, period, skey));
CREATE TABLE IF NOT EXISTS rolls(
  day TEXT NOT NULL, period TEXT NOT NULL, skey TEXT NOT NULL, name TEXT NOT NULL, student_id TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(day, period, skey));
CREATE TABLE IF NOT EXISTS detentions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, skey TEXT NOT NULL, name TEXT NOT NULL, student_id TEXT NOT NULL DEFAULT '',
  day TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', served_day TEXT);
"""

PRESENT = ("on-time", "tardy", "tardy-absent")       # what a check-in can be
STATUSES = PRESENT + ("absent", "expected")          # expected = class hasn't started, or is still in its on-time minutes


class Attendance:
    def __init__(self, log: TripLog, schedules: Schedules, settings: Callable[[], Dict[str, str]],
                 roster: Callable[[], Dict[str, List[dict]]], clock: Callable[[], float]):
        self.db, self.lock = log.db, log.lock
        self.schedules, self.settings, self.roster, self.clock = schedules, settings, roster, clock
        self.version = 0          # goes up on every change, so open admin pages know to refresh
        with self.lock:
            self.db.executescript(SCHEMA)
            self.db.commit()

    @property
    def on(self) -> bool:
        return self.settings()["attendance"] == "on"

    def now(self) -> datetime:
        return datetime.fromtimestamp(self.clock())

    # -- rules -----------------------------------------------------------
    def classify(self, at: datetime, cls: ClassTime) -> str:
        """On time up to N whole minutes after the bell, tardy up to a share of the class, then tardy-absent."""
        late = (at.replace(second=0, microsecond=0) - cls.start).total_seconds() / 60
        if late <= int(self.settings()["on_time_minutes"]):
            return "on-time"
        return "tardy" if late < cls.minutes * int(self.settings()["tardy_absent_percent"]) / 100 else "tardy-absent"

    def meeting(self, periods=None) -> Optional[ClassTime]:
        """The class meeting now; only among `periods` when given."""
        return next((c for c in self.schedules.meeting(self.now()) if periods is None or c.period in periods), None)

    def pass_window(self) -> Optional[dict]:
        """Why passes are closed right now (the first and last minutes of class), or None when they are open."""
        first, last = int(self.settings()["pass_block_first"]), int(self.settings()["pass_block_last"])
        now = self.now()
        for c in self.schedules.meeting(now):
            if last and now >= c.end - timedelta(minutes=last):
                return {"opens_at": None, "minutes": last}
            if first and now < c.start + timedelta(minutes=first):
                return {"opens_at": (c.start + timedelta(minutes=first)).timestamp(), "minutes": first}
        return None

    # -- writing ---------------------------------------------------------
    def _roll(self, day: str, period: str, students: List[dict]) -> None:
        self.db.executemany("INSERT OR IGNORE INTO rolls(day,period,skey,name,student_id) VALUES(?,?,?,?,?)",
                            [(day, period, skey(period, s["name"], s["id"]), s["name"], s["id"]) for s in students])

    def _save(self, day, period, key, at, status, method) -> None:
        self.db.execute("INSERT INTO checkins(day,period,skey,at,status,method) VALUES(?,?,?,?,?,?) "
                        "ON CONFLICT(day,period,skey) DO UPDATE SET at=excluded.at,status=excluded.status,method=excluded.method",
                        (day, period, key, at, status, method))

    def check_in(self, name: str, sid: str, cls: ClassTime) -> dict:
        """Record a scan. A second scan in the same class changes nothing and returns the first with new=False."""
        now, day, key = self.clock(), cls.start.date().isoformat(), skey(cls.period, name, sid)
        students = self.roster().get(cls.period, [])
        with self.lock:
            r = self.db.execute("SELECT at,status FROM checkins WHERE day=? AND period=? AND skey=?",
                                (day, cls.period, key)).fetchone()
            if r:
                return {"new": False, "status": r["status"], "at": r["at"]}
            status = self.classify(datetime.fromtimestamp(now), cls)
            self._roll(day, cls.period, students)
            self._save(day, cls.period, key, now, status, "scan")
            self.db.commit()
        self.version += 1
        return {"new": True, "status": status, "at": now}

    def mark(self, day: str, period: str, name: str, sid: str, status: str) -> None:
        """The teacher sets a student's status by hand. "absent" removes the check-in."""
        if status not in PRESENT + ("absent",):
            raise ValueError("Unknown status")
        today = self.now().date().isoformat()
        if date.fromisoformat(day).isoformat() > today:
            raise ValueError("That day hasn't happened yet")
        key = skey(period, name, sid)
        with self.lock:
            self._roll(day, period, self.roster().get(period, []) if day == today else [{"name": name, "id": sid}])
            if status == "absent":
                self.db.execute("DELETE FROM checkins WHERE day=? AND period=? AND skey=?", (day, period, key))
            else:
                r = self.db.execute("SELECT at FROM checkins WHERE day=? AND period=? AND skey=?", (day, period, key)).fetchone()
                at = r["at"] if r else self.clock() if day == today else None      # keep the real scan time if there is one
                self._save(day, period, key, at, status, "teacher")
            self.db.commit()
        self.version += 1

    # -- reading ---------------------------------------------------------
    def is_checked_in(self, day: str, period: str, key: str) -> bool:
        with self.lock:
            return self.db.execute("SELECT 1 FROM checkins WHERE day=? AND period=? AND skey=?", (day, period, key)).fetchone() is not None

    def _missing(self, day: str, period: str) -> str:
        """The status of someone with no check-in."""
        now = self.now()
        if day != now.date().isoformat():
            return "absent"
        cls = next((c for c in self.schedules.classes(now.date()) if c.period == period), None)
        minute = now.replace(second=0, microsecond=0)
        return "expected" if cls and minute <= cls.start + timedelta(minutes=int(self.settings()["on_time_minutes"])) else "absent"

    def records(self, start: Optional[str] = None, end: Optional[str] = None, period: Optional[str] = None) -> List[dict]:
        """One row per student per class held, newest day first. A class where nobody checked in is not counted."""
        sql, args = [], []
        for cond, v in (("r.day>=?", start), ("r.day<=?", end), ("r.period=?", period)):
            if v:
                sql.append(cond); args.append(v)
        with self.lock:
            rows = self.db.execute("SELECT r.day,r.period,r.skey,r.name,r.student_id AS id,c.at,c.status,c.method "
                                   "FROM rolls r LEFT JOIN checkins c USING(day,period,skey)"
                                   + (" WHERE " + " AND ".join(sql) if sql else ""), args).fetchall()
        out, missing = [], {}
        for r in rows:
            d = dict(r)
            if d["status"] is None:
                k = (d["day"], d["period"])
                if k not in missing:
                    missing[k] = self._missing(*k)
                d["status"] = missing[k]
            out.append(d)
        out.sort(key=lambda d: (period_sort_key(d["period"]), d["name"].lower()))
        out.sort(key=lambda d: d["day"], reverse=True)
        return out

    def day(self, day: str) -> dict:
        """Everything the Attendance page shows for one day."""
        d, today = date.fromisoformat(day), self.now().date()
        rows, classes = self.records(day, day), self.schedules.classes(d)
        if d == today:           # classes nobody has checked in to yet, and students added since the first check-in
            have = {(r["period"], r["skey"]) for r in rows}
            held = {c.period for c in classes} | {r["period"] for r in rows}
            for p, students in self.roster().items():
                if p not in held:
                    continue
                missing = self._missing(day, p)
                for s in students:
                    key = skey(p, s["name"], s["id"])
                    if (p, key) not in have:
                        rows.append({"day": day, "period": p, "skey": key, "name": s["name"], "id": s["id"],
                                     "at": None, "status": missing, "method": None})
            rows.sort(key=lambda r: (period_sort_key(r["period"]), r["name"].lower()))
        sched, cls = self.schedules.for_day(d), self.meeting() if d == today else None
        return {"date": day, "schedule": sched["name"] if sched else None, "current": cls.period if cls else None,
                "classes": [{"period": c.period, "name": c.label, "start": c.start.timestamp(), "end": c.end.timestamp()}
                            for c in classes],
                "counts": count(rows), "students": rows}

    def days(self) -> List[str]:
        with self.lock:
            return [r["day"] for r in self.db.execute("SELECT DISTINCT day FROM checkins ORDER BY day DESC")]

    def trends(self, start=None, end=None, period=None) -> dict:
        """Per-day counts and per-student totals."""
        daily: Dict[str, dict] = {}
        people: Dict[tuple, dict] = {}
        for r in self.records(start, end, period):       # newest first, so a student shows their latest name
            if r["status"] == "expected":
                continue
            day = daily.setdefault(r["day"], {"date": r["day"], **dict.fromkeys(PRESENT + ("absent",), 0)})
            who = people.setdefault((r["period"], r["skey"]), {"period": r["period"], "name": r["name"], "id": r["id"],
                                                               "days": 0, **dict.fromkeys(PRESENT + ("absent",), 0)})
            day[r["status"]] += 1
            who[r["status"]] += 1
            who["days"] += 1
        return {"daily": [daily[d] for d in sorted(daily)], "students": list(people.values())}

    # -- detention -------------------------------------------------------
    def detentions(self) -> List[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT id,name,student_id,day,reason,served_day FROM detentions ORDER BY day DESC, id DESC")]

    def add_detention(self, period: str, name: str, sid: str, reason: str) -> int:
        with self.lock:
            cur = self.db.execute("INSERT INTO detentions(skey,name,student_id,day,reason) VALUES(?,?,?,?,?)",
                                  (skey(period, name, sid), name, sid, self.now().date().isoformat(), reason))
            self.db.commit()
            return cur.lastrowid

    def serve_detention(self, det_id: int, served: bool) -> bool:
        with self.lock:
            cur = self.db.execute("UPDATE detentions SET served_day=? WHERE id=?",
                                  (self.now().date().isoformat() if served else None, det_id))
            self.db.commit()
            return cur.rowcount > 0

    def remove_detention(self, det_id: int) -> bool:
        with self.lock:
            cur = self.db.execute("DELETE FROM detentions WHERE id=?", (det_id,))
            self.db.commit()
            return cur.rowcount > 0


def count(rows: List[dict]) -> Dict[str, int]:
    out = dict.fromkeys(STATUSES, 0)
    for r in rows:
        out[r["status"]] += 1
    return out
