"""Acknowledgment: streaks and badges for students who follow the routine, and a weekly goal for the whole class.

Nothing here is stored except which badges the teacher has already mentioned to the student. Streaks and badges are worked
out from the check-ins and the trip log each time, so correcting a record corrects the streak too.

What counts (at most once per class per day, so taking extra passes earns nothing):
- Attendance: on time adds a day, tardy ends the streak. An absence does neither: it is often out of a student's hands,
  and Keel can't tell an excused one from the others.
- Hall pass: back within the pass length adds a day, coming back late ends the streak. Up to GRACE seconds late does neither,
  and neither does a trip the student didn't end (the teacher marked it returned, or no return was logged).

Streaks are only ever shown to that student and the teacher. A streak that ends is never announced.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from .attendance import Attendance
from .bank import skey
from .db import TripLog

SCHEMA = """
CREATE TABLE IF NOT EXISTS badges_told(
  period TEXT NOT NULL, skey TEXT NOT NULL, badge TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(period, skey, badge));
CREATE INDEX IF NOT EXISTS checkins_who ON checkins(period, skey);
CREATE INDEX IF NOT EXISTS trips_who ON trips(period, name);
"""
GRACE = 30           # seconds over the pass length that don't end a streak
RECENT_DAYS = 7      # how long a new badge stays on the teacher's list


@dataclass(frozen=True)
class Badge:
    key: str
    procedure: str   # "attendance" or "hall_pass"
    kind: str        # "streak" (days in a row) or "total" (days altogether, so one bad day doesn't undo it)
    need: int
    name: str
    text: str


BADGES = (
    Badge("on-time-5", "attendance", "streak", 5, "First Week", "5 days on time in a row"),
    Badge("on-time-10", "attendance", "streak", 10, "Perfect Ten", "10 days on time in a row"),
    Badge("on-time-25", "attendance", "streak", 25, "Clockwork", "25 days on time in a row"),
    Badge("on-time-50", "attendance", "total", 50, "Fifty Strong", "50 days on time altogether"),
    Badge("on-time-100", "attendance", "total", 100, "Century Club", "100 days on time altogether"),
    Badge("pass-3", "hall_pass", "streak", 3, "Boomerang", "Back on time 3 pass days in a row"),
    Badge("pass-10", "hall_pass", "streak", 10, "Homing Pigeon", "Back on time 10 pass days in a row"),
)
BY_KEY = {b.key: b for b in BADGES}
PROCEDURES = ("attendance", "hall_pass")


@dataclass
class Tally:
    """One student's progress in one procedure."""
    streak: int = 0
    best: int = 0
    total: int = 0
    days: List[str] = field(default_factory=list)               # days that counted
    earned: Dict[str, str] = field(default_factory=dict)        # badge -> the day it was earned


def tally(procedure: str, events: Iterable[Tuple[str, bool]]) -> Tally:
    """Add up (day, followed the routine?) events, oldest first."""
    t = Tally()
    for day, good in events:
        if not good:
            t.streak = 0
            continue
        if t.days and t.days[-1] == day:
            continue
        t.days.append(day)
        t.streak += 1
        t.total += 1
        t.best = max(t.best, t.streak)
        for b in BADGES:
            if b.procedure == procedure and b.need == (t.streak if b.kind == "streak" else t.total):
                t.earned.setdefault(b.key, day)
    return t


class Acknowledge:
    def __init__(self, log: TripLog, attendance: Attendance):
        self.db, self.lock, self.att = log.db, log.lock, attendance
        self.settings, self.roster = attendance.settings, attendance.roster
        self._goal: tuple = (None, None)
        with self.lock:
            self.db.executescript(SCHEMA)
            self.db.commit()

    @property
    def on(self) -> bool:
        return self.settings()["acknowledge"] == "on"

    def procedures(self) -> List[str]:
        return [p for p in PROCEDURES if self.settings()[p] == "on"]

    def today(self) -> str:
        return self.att.now().date().isoformat()

    # -- adding up -------------------------------------------------------
    def _attendance(self, period: Optional[str], key: Optional[str] = None) -> Dict[tuple, Tally]:
        where, args = self._where([("period=?", period), ("skey=?", key)])
        with self.lock:
            rows = self.db.execute("SELECT period,skey,day,status FROM checkins" + where + " ORDER BY day", args).fetchall()
        events: Dict[tuple, list] = {}
        for r in rows:
            events.setdefault((r["period"], r["skey"]), []).append((r["day"], r["status"] == "on-time"))
        return {k: tally("attendance", v) for k, v in events.items()}

    def _passes(self, period: Optional[str], name: Optional[str] = None, sid: str = "") -> Dict[tuple, Tally]:
        """Trips the student ended. With a name, only that student's."""
        conds = [("period=?", period), ("student_id=?" if sid else "name=?", sid or name)]
        where, args = self._where(conds, ["period<>''", "in_at IS NOT NULL", "source<>'manual'"])
        with self.lock:
            rows = self.db.execute("SELECT period,name,student_id,out_at,in_at,allowed FROM trips" + where + " ORDER BY out_at",
                                   args).fetchall()
        events: Dict[tuple, list] = {}
        for r in rows:
            over = round(r["in_at"] - r["out_at"]) - r["allowed"]
            if 0 < over <= GRACE:
                continue
            events.setdefault((r["period"], skey(r["period"], r["name"], r["student_id"])), []).append(
                (datetime.fromtimestamp(r["out_at"]).date().isoformat(), over <= 0))
        return {k: tally("hall_pass", v) for k, v in events.items()}

    @staticmethod
    def _where(conds, fixed=()) -> Tuple[str, list]:
        used = [(c, v) for c, v in conds if v]
        parts = list(fixed) + [c for c, _ in used]
        return (" WHERE " + " AND ".join(parts) if parts else ""), [v for _, v in used]

    def progress(self, period: str, name: str, sid: str) -> Dict[str, Tally]:
        """One student in one class, for each procedure that is on."""
        key = skey(period, name, sid)
        read = {"attendance": lambda: self._attendance(period, key), "hall_pass": lambda: self._passes(period, name, sid)}
        return {p: read[p]().get((period, key), Tally()) for p in self.procedures()}

    # -- the moment it happens -------------------------------------------
    def _praise(self, t: Tally, words: str) -> Optional[dict]:
        """What to add on the kiosk right after today's event counted: the streak (from the second day) and any new badge."""
        new = [badge_info(BY_KEY[k]) for k, day in t.earned.items() if day == self.today()]
        text = words.format(n=t.streak) if t.streak > 1 else ""
        return {"text": text, "badges": new} if text or new else None

    def checked_in(self, period: str, name: str, sid: str, status: str) -> Optional[dict]:
        """Call for a new check-in only. None unless it was on time."""
        if not self.on or status != "on-time":
            return None
        key = skey(period, name, sid)
        return self._praise(self._attendance(period, key).get((period, key), Tally()), "That's {n} days in a row.")

    def returned(self, period: str, name: str, sid: str) -> Optional[dict]:
        """Call when a student ends their trip on time. None if a trip earlier today already counted."""
        if not self.on or not period:
            return None
        today = self.today()
        rows = self._trips_today(period, name, sid)
        if rows != 1:
            return None
        t = self._passes(period, name, sid).get((period, skey(period, name, sid)), Tally())
        return self._praise(t, "Back on time {n} pass days in a row.") if t.days and t.days[-1] == today else None

    def _trips_today(self, period: str, name: str, sid: str) -> int:
        """Trips ended on time today."""
        start = datetime.combine(self.att.now().date(), datetime.min.time()).timestamp()
        with self.lock:
            return self.db.execute(
                "SELECT COUNT(*) FROM trips WHERE period=? AND " + ("student_id=?" if sid else "name=?") +
                " AND out_at>=? AND source<>'manual' AND in_at IS NOT NULL AND round(in_at-out_at)<=allowed",
                (period, sid or name, start)).fetchone()[0]

    # -- one student's card ----------------------------------------------
    def card(self, period: str, name: str, sid: str) -> dict:
        """Everything about one student, for the kiosk (when they ask) and the teacher. Never includes the ID."""
        done = self.progress(period, name, sid)
        main = done.get("attendance") or done.get("hall_pass") or Tally()       # the grid shows one procedure
        return {"student": name, "period": period, "today": self.today(), "days": main.days,
                "procedures": {p: {"streak": t.streak, "best": t.best, "total": t.total} for p, t in done.items()},
                "badges": [{**badge_info(b), "on": done[b.procedure].earned.get(b.key),
                            "have": done[b.procedure].streak if b.kind == "streak" else done[b.procedure].total}
                           for b in BADGES if b.procedure in done]}

    # -- the teacher's page ----------------------------------------------
    def students(self, period: Optional[str] = None) -> List[dict]:
        done = {}
        if "attendance" in self.procedures():
            done["attendance"] = self._attendance(period)
        if "hall_pass" in self.procedures():
            done["hall_pass"] = self._passes(period)
        out = []
        for p, people in self.roster().items():
            if period and p != period:
                continue
            for s in people:
                key = (p, skey(p, s["name"], s["id"]))
                mine = {proc: t.get(key, Tally()) for proc, t in done.items()}
                earned = {k: d for t in mine.values() for k, d in t.earned.items()}
                out.append({"period": p, "name": s["name"], "id": s["id"],
                            **{proc: {"streak": t.streak, "best": t.best, "total": t.total} for proc, t in mine.items()},
                            "badges": [{**badge_info(b), "on": earned[b.key]} for b in BADGES if b.key in earned]})
        return out

    def to_mention(self, students: List[dict]) -> List[dict]:
        """Badges from the last week that the teacher hasn't mentioned yet, newest first."""
        since = (self.att.now().date() - timedelta(days=RECENT_DAYS - 1)).isoformat()
        with self.lock:
            told = {tuple(r) for r in self.db.execute("SELECT period,skey,badge FROM badges_told")}
        out = [{"period": s["period"], "name": s["name"], "badge": b} for s in students for b in s["badges"]
               if b["on"] >= since and (s["period"], skey(s["period"], s["name"], s["id"]), b["key"]) not in told]
        return sorted(out, key=lambda x: x["badge"]["on"], reverse=True)

    def mention(self, period: str, name: str, sid: str, badge: str, told: bool = True) -> None:
        if badge not in BY_KEY:
            raise ValueError("Unknown badge")
        key = (period, skey(period, name, sid), badge)
        with self.lock:
            if told:
                self.db.execute("INSERT OR IGNORE INTO badges_told(period,skey,badge,at) VALUES(?,?,?,?)", (*key, self.att.clock()))
            else:
                self.db.execute("DELETE FROM badges_told WHERE period=? AND skey=? AND badge=?", key)
            self.db.commit()

    # -- the class goal --------------------------------------------------
    def class_goal(self) -> Optional[dict]:
        """The share of this week's check-ins that were on time, for the class meeting now. Public: no names, and absences are
        left out so nobody's absence costs the class. None when there is nothing to show."""
        target = int(self.settings()["class_goal"])
        cls = self.att.meeting() if self.on and self.att.on and target else None
        if not cls:
            return None
        day = cls.start.date()
        key = (cls.period, day, self.att.version)
        if self._goal[0] != key:            # asked for on every screen update, so only counted when something changed
            with self.lock:
                r = self.db.execute("SELECT COUNT(*) AS n, SUM(status='on-time') AS good FROM checkins WHERE period=? AND day>=? AND day<=?",
                                    (cls.period, (day - timedelta(days=day.weekday())).isoformat(), day.isoformat())).fetchone()
            self._goal = (key, int(100 * r["good"] / r["n"]) if r["n"] else None)
        percent = self._goal[1]
        return None if percent is None else {"class": cls.label, "percent": percent, "target": target}


def badge_info(b: Badge) -> dict:
    return {"key": b.key, "procedure": b.procedure, "kind": b.kind, "need": b.need, "name": b.name, "text": b.text}
