"""A practice school day that starts now, for trying things out after hours:  python tools/practice.py

Short classes run back to back, and made-up students scan in, take the pass and come back. Everything happens in its own
folder (data/practice, emptied at each start) and on its own port, so real students, settings and records are never touched.
"""
import argparse
import json
import os
import random
import shutil
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PASS_SECONDS = 90
PASSWORD = "practice day"      # made-up students, and only this computer can open it


def school_day(now: datetime, minutes: int, passing: int = 2, most: int = 8) -> dict:
    """Classes of this many minutes, the first starting in 1 to 2 minutes, for as many as fit before midnight."""
    start, periods = now.replace(second=0, microsecond=0) + timedelta(minutes=2), {}
    while len(periods) < most:
        end = start + timedelta(minutes=minutes)
        if end.date() != now.date():
            break
        n = len(periods) + 1
        periods[str(n)] = {"name": f"Period {n}", "start": start.strftime("%H:%M"), "end": end.strftime("%H:%M")}
        start = end + timedelta(minutes=passing)
    return {"name": "Practice day", "days_of_week": [], "override_dates": [now.date().isoformat()],
            "passing_minutes": passing, "periods": periods}


def set_up(folder: Path, now: datetime, minutes: int) -> dict:
    """Write a fresh practice folder and return its roster."""
    day = school_day(now, minutes)
    if not day["periods"]:
        raise SystemExit("It is too close to midnight for a class to fit. Try a smaller --minutes, or wait until after midnight.")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    classes = list(json.loads((ROOT / "rosters" / "scale-test.json").read_text(encoding="utf-8")).values())
    roster = {p: classes[i % len(classes)] for i, p in enumerate(day["periods"])}
    buffer = str(max(1, minutes // 5))
    settings = {"identify": "scan", "test_controls": "show", "pass_seconds": str(PASS_SECONDS), "on_time_minutes": "0",
                "pass_block_first": buffer, "pass_block_last": buffer, "checkout": "on"}
    try:      # look like the real one: same theme, bottom bar and class goal
        real = json.loads((ROOT / "data" / "settings.json").read_text(encoding="utf-8"))
        settings.update({k: v for k, v in real.items() if k in ("theme", "acknowledge", "class_goal", "checkout_tap") or k.startswith("footer_")})
    except (OSError, ValueError):
        pass
    later = lambda days: (now + timedelta(days=days)).date().isoformat()
    board = {"events": [{"date": later(0), "text": "Club sign-ups"}, {"date": later(2), "text": "Outline due"}, {"date": later(9), "text": "No school"}],
             "posts": [{"title": "Bring your outline", "text": "One page, typed or by hand. We trade papers at the start of class."}],
             "entry": ["Scan your ID", "Take your seat", "Start the warm-up"]}
    for name, content in (("roster", roster), ("schedules", [day]), ("settings", settings), ("board", board)):
        (folder / f"{name}.json").write_text(json.dumps(content, indent=1), encoding="utf-8")
    return roster


def past_weeks(folder: Path, roster: dict, now: datetime, rng: random.Random, weeks: int = 9) -> None:
    """Made-up check-ins and pass trips for the school days before today, so streaks and badges have something to show.
    A third of each class is one day short of a badge, so some are earned as soon as they check in."""
    from classroom.attendance import Attendance
    from classroom.db import TripLog
    from classroom.schedule import Schedules

    log = TripLog(folder / "records.db")
    Attendance(log, Schedules(), dict, dict, now.timestamp)      # makes the attendance tables
    days = [d for d in (now - timedelta(days=n) for n in range(weeks * 7, 0, -1)) if d.weekday() < 5]
    rolls, checkins, trips = [], [], []
    for period, people in roster.items():
        for n, s in enumerate(people):
            late = {i for i in range(len(days)) if rng.random() < rng.choice((0.02, 0.1, 0.25))}
            if n % 3 == 0:
                run = rng.choice((4, 9, 24))
                late = {i for i in late if i < len(days) - run} | {len(days) - run - 1}
            flyer = n % 4 == 0                                   # takes the pass about once a week
            for i, day in enumerate(days):
                iso, bell = day.date().isoformat(), day.replace(hour=8, minute=0, second=0, microsecond=0).timestamp()
                rolls.append((iso, period, s["id"], s["name"], s["id"]))
                if i not in late and n % 3 and rng.random() < 0.04:
                    continue                                     # absent
                checkins.append((iso, period, s["id"], bell + (400 if i in late else -60), "tardy" if i in late else "on-time"))
                if flyer and i % 5 == n % 5:
                    took = rng.choice((200, 260, 320, 380, 390, 520))
                    trips.append((period, s["name"], s["id"], bell + 1200, bell + 1200 + took, 420, "scan", "scan"))
    with log.db:
        log.db.executemany("INSERT INTO rolls(day,period,skey,name,student_id) VALUES(?,?,?,?,?)", rolls)
        log.db.executemany("INSERT INTO checkins(day,period,skey,at,status) VALUES(?,?,?,?,?)", checkins)
        log.db.executemany("INSERT INTO trips(period,name,student_id,out_at,in_at,allowed,source,method) VALUES(?,?,?,?,?,?,?,?)", trips)
    log.db.close()


def add_resources(checkout) -> None:
    """One resource of each kind, so there is something to borrow and labels to print."""
    checkout.add("Calculator", "numbered", 12)
    checkout.add("Headphones", "numbered", 6, due="day")
    checkout.add("Textbook", "own", due="14", codes=[f"TX{n}" for n in range(40210, 40216)])
    checkout.add("Ruler", "counted", 20)


def plan(ids: list, cls: dict, buffer: int, rng: random.Random) -> list:
    """What the students of one class will do, as (time, ID): most arrive around the bell, a few are late, two never come.
    Three ask for the pass, the last one just before passes close, so somebody is still out as class wraps up."""
    ids = rng.sample(ids, len(ids))
    came, late = ids[2:], ids[2:5]
    todo = [(cls["start"] + (rng.uniform(65, 110) if i in late else rng.uniform(-50, 55)), i) for i in came]
    opens, closes = cls["start"] + buffer * 60, cls["end"] - buffer * 60
    asks = [opens + 15, opens + 40, closes - 30]
    return sorted(todo + list(zip(asks, came[5:8])))


def students(base: str, roster: dict, stop: threading.Event) -> None:
    """Made-up students, using the same scan the kiosk sends."""
    rng, period, todo, back, heard = random.Random(), None, [], {}, {}
    borrows = []           # (time, item, ID, whether to scan the item back in)

    def call(path, body=None):
        req = urllib.request.Request(base + path, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)

    while not stop.wait(1):
        try:
            s = call("/api/state")
            cls, now = s["class"], s["now"]
            if cls and cls["period"] != period:
                period = cls["period"]
                todo = plan([x["id"] for x in roster.get(period, [])], cls, int(s["settings"]["pass_block_first"]), rng)
                if now > cls["start"] + 60:      # started partway through: skip what is already past
                    todo = [t for t in todo if t[0] > now]
                # Three borrow a calculator. The last one forgets to bring it back.
                here, first = [i for _, i in todo[:3]], cls["start"] + 125
                borrows = [(first + 20 * n, f"CALC-{n + 1:02d}", i, "out") for n, i in enumerate(here)]
                borrows += [(first + 120 + 20 * n, f"CALC-{n + 1:02d}", i, "in") for n, i in enumerate(here[:-1])]
                borrows = sorted(b for b in borrows if b[0] > now)
            while borrows and borrows[0][0] <= now:
                _, item, sid, way = borrows.pop(0)
                if s["settings"]["checkout"] == "on":
                    call("/api/scan", {"id": item} if way == "in" else {"id": sid, "item": item})
            while todo and todo[0][0] <= now:
                call("/api/scan", {"id": todo.pop(0)[1]})
            find = lambda who: next((x["id"] for x in roster.get(who["period"], []) if x["name"] == who["student"]), None)
            if s["out"]:                         # comes back after a while, sometimes late
                trip = s["out"]["started_at"]
                if trip not in back:
                    back = {trip: now + rng.choice((55, 75, PASS_SECONDS + 20))}
                if now >= back[trip]:
                    call("/api/scan", {"id": find(s["out"])})
            elif s["called"]:                    # next in line: walks up and scans
                who = (s["called"]["period"], s["called"]["student"])
                if who not in heard:
                    heard = {who: now + 6}
                if now >= heard[who]:
                    call("/api/scan", {"id": find(s["called"])}); heard = {}
        except Exception:      # the server is starting or stopping
            pass


def main() -> None:
    ap = argparse.ArgumentParser(description="Run a practice school day that starts now.")
    ap.add_argument("--minutes", type=int, default=12, help="length of each class (default 12, at least 8)")
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--no-students", action="store_true", help="only the school day; do the scanning yourself")
    args = ap.parse_args()
    if not 8 <= args.minutes <= 120:
        ap.error("--minutes must be from 8 to 120")
    for k in [k for k in os.environ if k.startswith("CLASSROOM_")]:
        del os.environ[k]                        # never point practice at the real roster, settings or sensor
    folder = ROOT / "data" / "practice"
    roster = set_up(folder, datetime.now(), args.minutes)
    os.environ["CLASSROOM_DATA"] = str(folder)
    sys.path.insert(0, str(ROOT))
    past_weeks(folder, roster, datetime.now(), random.Random())
    import uvicorn
    from classroom.auth import Auth

    Auth(folder / "password.json").set_password(PASSWORD)
    from classroom.app import app

    add_resources(app.state.checkout)

    base, buffer = f"http://localhost:{args.port}", max(1, args.minutes // 5)
    print(f"\n  Practice day: {len(roster)} classes of {args.minutes} minutes. The first starts in 1 to 2 minutes."
          f"\n  Passes open {plural(buffer)} in and close {plural(buffer)} before the end.\n"
          f"\n  To see a student's streaks: press My streaks and badges on the kiosk, then type an ID from the Roster page."
          f"\n  To borrow something: type CALC-05 at the kiosk, then an ID. Type CALC-05 again to return it.\n"
          f"\n  Teacher pages: {base}/admin.html   (password: {PASSWORD})\n  Kiosk:         {base}/\n  Classboard:    {base}/classboard.html\n  Press Ctrl+C to stop.\n", flush=True)
    stop = threading.Event()
    if not args.no_students:
        threading.Thread(target=students, args=(f"http://127.0.0.1:{args.port}", roster, stop), daemon=True).start()
    try:
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    finally:
        stop.set()


def plural(n: int) -> str:
    return f"{n} minute{'' if n == 1 else 's'}"


if __name__ == "__main__":
    main()
