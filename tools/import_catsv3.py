"""Bring a CATSv3 folder's data into this app: roster, bell schedules, past scans and detentions.

    python tools/import_catsv3.py ~/cats_v3

Stop the server first. The CATSv3 folder is only read. An existing roster.json or schedules.json is kept next to the
new one as *.bak. Running it again adds nothing twice.
"""
import argparse
import json
import os
import shutil
import sys
import time
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from classroom.attendance import Attendance  # noqa: E402
from classroom.bank import skey  # noqa: E402
from classroom.db import open_records  # noqa: E402
from classroom.roster import normalize_period, parse_csv  # noqa: E402
from classroom.schedule import Schedules, clean_schedules  # noqa: E402
from classroom.state import DEFAULTS  # noqa: E402


def read_json(path: Path, notes: list):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        notes.append(f"{path.name} is not valid JSON, skipped.")
        return {}


def read_schedules(folder: Path, notes: list) -> list:
    """The schedule files, "standard" first. A day or date can only follow one schedule here: when files clash, a special
    schedule (one with no weekdays) keeps the date, then the first by name."""
    items = []
    files = [f for f in folder.glob("*.json") if not f.name.startswith("._") and f.stat().st_size]
    for f in sorted(files, key=lambda f: (f.stem != "standard", f.stem)):
        s = read_json(f, notes)
        if not s.get("periods"):
            continue
        name = s.get("name") or f.stem.replace("_", " ").capitalize()
        if any(i["name"].lower() == name.lower() for i in items):
            name = f"{name} ({f.stem})"
        items.append({**s, "name": name})
    taken, clashes = {}, defaultdict(list)
    for item in sorted(items, key=lambda i: bool(i.get("days_of_week"))):
        for key in ("days_of_week", "override_dates"):
            keep = []
            for d in item.get(key, []):
                owner = taken.setdefault(str(d).lower(), item["name"])
                if owner == item["name"]:
                    keep.append(d)
                else:
                    clashes[(owner, item["name"])].append(str(d))
            item[key] = keep
    for (owner, other), days in clashes.items():
        notes.append(f"{owner} and {other} both claimed {', '.join(days)}. Kept on {owner}.")
    out = []
    for item in items:
        try:
            out += clean_schedules([item])
        except ValueError as e:
            notes.append(f"Schedule skipped. {e}")
    return out


def main(source: Path, data: Path) -> list:
    src, notes = source / "data" if (source / "data").is_dir() else source, []
    if not (src / "students.csv").exists() and not (src / "schedules").is_dir():
        sys.exit(f"{source} doesn't look like a CATSv3 folder (no data/students.csv or data/schedules).")
    data.mkdir(parents=True, exist_ok=True)

    def save(name: str, value) -> None:
        path, text = data / name, json.dumps(value, indent=1)
        if path.exists() and path.read_text(encoding="utf-8") != text:
            bak = path.with_suffix(".json.bak")
            shutil.copy(path, bak if not bak.exists() else path.with_suffix(f".json.{int(time.time())}.bak"))
        path.write_text(text, encoding="utf-8")

    roster = {}
    if (src / "students.csv").exists():
        roster, warnings, errors = parse_csv((src / "students.csv").read_text(encoding="utf-8-sig"))
        notes += warnings + errors
        if roster:
            save("roster.json", roster)
            print(f"Roster: {sum(map(len, roster.values()))} students in {len(roster)} periods")
    schedules = read_schedules(src / "schedules", notes) if (src / "schedules").is_dir() else []
    if schedules:
        save("schedules.json", schedules)
        print(f"Bell schedules: {', '.join(s['name'] for s in schedules)}")

    log = open_records(data)
    att = Attendance(log, Schedules(items=schedules), lambda: DEFAULTS, lambda: roster, time.time)
    people = {(p, s["id"]): s for p, students in roster.items() for s in students}
    names = {s["id"]: s["name"] for students in roster.values() for s in students}

    def class_for(day: date, period: str, at: datetime):
        """The class this scan was for. CATSv3 kept only the time, so look at the day's schedule, then any that fits."""
        ordered = sorted(schedules, key=lambda s: s != att.schedules.for_day(day))
        found = [c for s in ordered for c in Schedules(items=[{**s, "override_dates": [day.isoformat()]}]).classes(day) if c.period == period]
        return next((c for c in found if c.opens <= at <= c.end), None)

    scans = unsure = 0
    for f in sorted((src / "scans").glob("*.json")) if (src / "scans").is_dir() else []:
        try:
            day = date.fromisoformat(f.stem)
        except ValueError:
            continue
        held = defaultdict(list)
        for key, rec in read_json(f, notes).items():
            sid, _, period = key.rpartition("_")
            if sid and rec.get("time"):
                held[normalize_period(period)].append((sid, rec["time"]))
        for period, rows in held.items():
            att._roll(f.stem, period, roster.get(period, []) + [
                {"name": names.get(sid, f"Former student {sid[-3:]}"), "id": sid} for sid, _ in rows if (period, sid) not in people])
            for sid, hhmm in rows:
                at = datetime.combine(day, datetime.strptime(hhmm, "%H:%M").time())
                cls = class_for(day, period, at)
                unsure += cls is None
                scans += log.db.execute("INSERT OR IGNORE INTO checkins(day,period,skey,at,status,method) VALUES(?,?,?,?,?,'import')",
                                        (f.stem, period, skey(period, "", sid), at.timestamp(), att.classify(at, cls) if cls else "on-time")).rowcount
    if unsure:
        notes.append(f"{unsure} old scans don't fit any bell schedule you have now, so they are listed as on time.")
    print(f"Attendance: {scans} check-ins added")

    if (src / "detention.json").exists():
        added = 0
        have = {(d["student_id"], d["day"], d["reason"]) for d in att.detentions()}
        for sid, rows in read_json(src / "detention.json", notes).items():
            for d in rows:
                if (sid, d["date"], d.get("reason", "")) in have:
                    continue
                log.db.execute("INSERT INTO detentions(skey,name,student_id,day,reason,served_day) VALUES(?,?,?,?,?,?)",
                               (sid, names.get(sid, f"Former student {sid[-3:]}"), sid, d["date"], d.get("reason", ""),
                                (d.get("served_date") or d["date"]) if d.get("served") else None))
                added += 1
        print(f"Detentions: {added} added (turn the list on in Settings)")
    log.db.commit()
    return notes


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="the CATSv3 folder (the one with app.py)")
    ap.add_argument("--data", type=Path, default=Path(os.environ.get("CLASSROOM_DATA", ROOT / "data")))
    args = ap.parse_args()
    found = main(args.folder.expanduser(), args.data)
    if found:
        print("\nPlease check:")
        for n in found:
            print("  -", n)
