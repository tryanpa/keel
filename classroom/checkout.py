"""Resource checkout: things students borrow, and who has them.

Lives in the same SQLite file as the trip log. A resource is a kind of thing ("Calculator"). It is tracked in one of three ways:
  numbered  the app gives each item an ID (CALC-01) and prints its label
  own       each item already has a barcode, such as a school asset tag
  counted   no item IDs, only how many are out. One barcode stands for all of them
A checkout keeps the names it was made with, so the log still reads correctly after a resource or a student is removed.
"""
import re
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple

from .attendance import Attendance
from .bank import skey
from .db import TripLog, day_bounds
from .state import PassState, Student

SCHEMA = """
CREATE TABLE IF NOT EXISTS resources(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, code TEXT NOT NULL DEFAULT '',
  total INTEGER NOT NULL DEFAULT 0, due TEXT NOT NULL DEFAULT 'class');
CREATE TABLE IF NOT EXISTS resource_items(
  id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id INTEGER NOT NULL, code TEXT NOT NULL UNIQUE COLLATE NOCASE,
  label TEXT NOT NULL, lost INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS checkouts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id INTEGER NOT NULL, item_id INTEGER, item TEXT NOT NULL,
  skey TEXT NOT NULL, period TEXT NOT NULL, name TEXT NOT NULL, student_id TEXT NOT NULL DEFAULT '',
  out_at REAL NOT NULL, due_at REAL NOT NULL, in_at REAL, ended_by TEXT);
CREATE INDEX IF NOT EXISTS checkouts_open ON checkouts(in_at, resource_id);
"""

KINDS = ("numbered", "own", "counted")
MAX_ITEMS = 500           # of one resource
MAX_CODE = 40
JUST_NOW = 10             # seconds after a checkout when scanning the item again is taken as the same scan, not a return


def clean_due(due: str) -> str:
    """When things are due back: "class", "day", or a number of days."""
    if due in ("class", "day"):
        return due
    if due.isdigit() and 1 <= int(due) <= 365:
        return str(int(due))
    raise ValueError("Due back must be the end of class, the same day, or 1 to 365 days")


def clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not 1 <= len(name) <= 60:
        raise ValueError("Enter a name of up to 60 characters")
    return name


class Checkout:
    def __init__(self, log: TripLog, state: PassState, attendance: Attendance):
        self.db, self.lock, self.state, self.attendance = log.db, log.lock, state, attendance
        self.version = 0          # goes up on every change, so open admin pages know to refresh
        with self.lock:
            self.db.executescript(SCHEMA)
            self.db.commit()

    @property
    def on(self) -> bool:
        return self.state.settings["checkout"] == "on"

    @property
    def tap(self) -> bool:
        """After an ID scan, does the kiosk ask what the student needs?"""
        return self.on and self.state.settings["checkout_tap"] == "on"

    def _all(self, sql: str, *args) -> List[dict]:
        return [dict(r) for r in self.db.execute(sql, args)]

    def _one(self, sql: str, *args) -> Optional[dict]:
        r = self.db.execute(sql, args).fetchone()
        return dict(r) if r else None

    def _changed(self) -> None:
        self.db.commit()
        self.version += 1

    # -- what there is -----------------------------------------------------
    def _resource(self, rid: int) -> dict:
        r = self._one("SELECT * FROM resources WHERE id=?", rid)
        if r is None:
            raise LookupError("No such resource")
        return r

    def _find(self, code: str) -> Optional[dict]:
        """What a barcode stands for: {"resource", "item"}, where item is None for a counted resource."""
        code = (code or "").strip()
        if not code or code in self.state.by_id:       # a student ID always means the student
            return None
        item = self._one("SELECT * FROM resource_items WHERE code=?", code)
        if item:
            return {"resource": self._resource(item["resource_id"]), "item": item}
        r = self._one("SELECT * FROM resources WHERE kind='counted' AND code=? COLLATE NOCASE", code)
        return {"resource": r, "item": None} if r else None

    def find(self, code: str) -> Optional[dict]:
        with self.lock:
            return self._find(code)

    def _check_code(self, code: str) -> str:
        code = code.strip()
        if not 3 <= len(code) <= MAX_CODE:
            raise ValueError(f"{code or 'A blank barcode'}: a barcode needs 3 to {MAX_CODE} characters")
        if not all(32 <= ord(c) < 127 for c in code):
            raise ValueError(f"{code}: use plain letters, numbers and symbols")
        if self.state.find_students(code):
            raise ValueError(f"{code} is a student ID, so it can't be used for an item")
        if self._find(code):
            raise ValueError(f"{code} is already used by another item")
        return code

    def _free_prefix(self, name: str) -> str:
        """CALC for Calculator, or CALC2 when CALC is taken."""
        base = re.sub(r"[^A-Z0-9]", "", name.upper())[:4]
        if len(base) < 2 or not re.search("[A-Z]", base):
            base = "ITEM"
        n, taken = 1, lambda p: self._one("SELECT 1 FROM resources WHERE code=? COLLATE NOCASE", p) or self.state.find_students(p)
        while taken(base if n == 1 else f"{base}{n}"):
            n += 1
        return base if n == 1 else f"{base}{n}"

    def _add_items(self, r: dict, count: int, codes: List[str]) -> None:
        have = self._all("SELECT code,label FROM resource_items WHERE resource_id=?", r["id"])
        if r["kind"] == "numbered":
            last = max((int(i["label"]) for i in have), default=0)
            new = [(f"{r['code']}-{n:02d}", f"{n:02d}") for n in range(last + 1, last + count + 1)]
        else:
            new = [(c.strip(), c.strip()) for c in codes if c.strip()]
        if not new:
            raise ValueError("Enter at least one barcode" if r["kind"] == "own" else "Enter how many there are")
        if len(have) + len(new) > MAX_ITEMS:
            raise ValueError(f"A resource can have up to {MAX_ITEMS} items")
        for code, label in new:           # one at a time, so a barcode listed twice is caught as well
            self.db.execute("INSERT INTO resource_items(resource_id,code,label) VALUES(?,?,?)", (r["id"], self._check_code(code), label))

    def _add(self, name: str, kind: str, count: int, due: str, prefix: str, codes: List[str]) -> int:
        name, due = clean_name(name), clean_due(due)
        if kind not in KINDS:
            raise ValueError("Unknown kind of resource")
        if self._one("SELECT 1 FROM resources WHERE name=? COLLATE NOCASE", name):
            raise ValueError(f"There is already a resource named {name}")
        if kind != "own" and not 1 <= count <= MAX_ITEMS:
            raise ValueError(f"{name}: how many must be from 1 to {MAX_ITEMS}")
        code = ""
        if kind != "own":
            code = prefix.strip().upper() or self._free_prefix(name)
            if not re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{2,10}", code):
                raise ValueError("The start of the ID needs 2 to 10 letters or numbers, with at least one letter")
            if self._one("SELECT 1 FROM resources WHERE code=? COLLATE NOCASE", code):
                raise ValueError(f"Another resource already uses {code}")
            if kind == "counted":
                code = self._check_code(code if len(code) > 2 else code + "-ALL")
        rid = self.db.execute("INSERT INTO resources(name,kind,code,total,due) VALUES(?,?,?,?,?)",
                              (name, kind, code, count if kind == "counted" else 0, due)).lastrowid
        if kind != "counted":
            self._add_items(self._resource(rid), count, codes)
        return rid

    def _write(self, work: Callable):
        """Do all of it or none of it."""
        with self.lock:
            try:
                out = work()
            except Exception:
                self.db.rollback()
                raise
            self._changed()
            return out

    def add(self, name: str, kind: str, count: int = 0, due: str = "class", prefix: str = "", codes: Optional[List[str]] = None) -> int:
        return self._write(lambda: self._add(name, kind, count, due, prefix, codes or []))

    def add_list(self, text: str, kind: str) -> int:
        """Several resources at once, one a line: name, how many, days until due (or "class" or "day"; class when left out)."""
        def work():
            n = 0
            for number, line in enumerate(text.splitlines(), 1):
                cells = [c.strip() for c in re.split(r"\t|,", line)]
                if not any(cells) or (number == 1 and cells[0].lower() in ("name", "resource", "item")):
                    continue
                if len(cells) < 2 or not cells[1].isdigit():
                    raise ValueError(f"Line {number}: enter a name, a comma, and how many there are")
                try:
                    self._add(cells[0], kind, int(cells[1]), (cells[2].lower() if len(cells) > 2 else "") or "class", "", [])
                except ValueError as e:
                    raise ValueError(f"Line {number}: {e}")
                n += 1
            if not n:
                raise ValueError("Paste at least one line")
            return n
        return self._write(work)

    def edit(self, rid: int, name: str, due: str, total: Optional[int] = None) -> None:
        """Rename it, or change when it is due. Things already out keep the time they were given."""
        def work():
            r, new = self._resource(rid), clean_name(name)
            if self._one("SELECT 1 FROM resources WHERE name=? COLLATE NOCASE AND id<>?", new, rid):
                raise ValueError(f"There is already a resource named {new}")
            count = r["total"] if total is None or r["kind"] != "counted" else total
            if r["kind"] == "counted" and not 1 <= count <= MAX_ITEMS:
                raise ValueError(f"How many must be from 1 to {MAX_ITEMS}")
            self.db.execute("UPDATE resources SET name=?,due=?,total=? WHERE id=?", (new, clean_due(due), count, rid))
        self._write(work)

    def add_items(self, rid: int, count: int = 0, codes: Optional[List[str]] = None) -> None:
        def work():
            r = self._resource(rid)
            if r["kind"] == "counted":
                raise ValueError("Change how many there are instead")
            self._add_items(r, count, codes or [])
        self._write(work)

    def remove(self, rid: int) -> None:
        def work():
            self._resource(rid)
            if self._one("SELECT 1 FROM checkouts WHERE resource_id=? AND in_at IS NULL", rid):
                raise ValueError("Some are still checked out. Mark them returned first.")
            self.db.execute("DELETE FROM resource_items WHERE resource_id=?", (rid,))
            self.db.execute("DELETE FROM resources WHERE id=?", (rid,))
        self._write(work)

    def _item(self, item_id: int) -> dict:
        i = self._one("SELECT * FROM resource_items WHERE id=?", item_id)
        if i is None:
            raise LookupError("No such item")
        return i

    def remove_item(self, item_id: int) -> None:
        def work():
            self._item(item_id)
            if self._one("SELECT 1 FROM checkouts WHERE item_id=? AND in_at IS NULL", item_id):
                raise ValueError("It is still checked out. Mark it returned first.")
            self.db.execute("DELETE FROM resource_items WHERE id=?", (item_id,))
        self._write(work)

    def set_lost(self, item_id: int, lost: bool) -> None:
        """A lost item can't be tapped, and the checkout it was lost on ends. Scanning it again means it was found."""
        def work():
            self._item(item_id)
            self.db.execute("UPDATE resource_items SET lost=? WHERE id=?", (int(lost), item_id))
            if lost:
                self.db.execute("UPDATE checkouts SET in_at=?,ended_by='lost' WHERE item_id=? AND in_at IS NULL", (self.state.clock(), item_id))
        self._write(work)

    # -- borrowing and returning -------------------------------------------
    @staticmethod
    def _title(found: dict) -> str:
        return found["resource"]["name"] + (f" {found['item']['label']}" if found["item"] else "")

    def _open(self, found: dict) -> Optional[dict]:
        """The checkout this very item is out on."""
        return self._one("SELECT * FROM checkouts WHERE item_id=? AND in_at IS NULL", found["item"]["id"]) if found["item"] else None

    def _end(self, checkout_id: int, how: str) -> None:
        self.db.execute("UPDATE checkouts SET in_at=?,ended_by=? WHERE id=? AND in_at IS NULL", (self.state.clock(), how, checkout_id))

    def due_at(self, due: str, period: str) -> float:
        """The end of the class meeting now (the student's own if it is), the end of the last class, or the end of a later day.
        When there is no such class any more, the end of the day."""
        now = self.attendance.now()
        midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time())
        if due == "class":
            cls = self.attendance.meeting({period}) or self.attendance.meeting()
            return (cls.end if cls and cls.end > now else midnight).timestamp()
        if due == "day":
            last = max((c.end for c in self.attendance.schedules.classes(now.date())), default=now)
            return (last if last > now else midnight).timestamp()
        return datetime.combine(now.date() + timedelta(days=int(due) + 1), datetime.min.time()).timestamp()

    def scan_item(self, found: dict) -> dict:
        """An item was scanned on its own. If it is out it comes back; if not, the kiosk asks for a student ID."""
        with self.lock:
            res, out = {"item": self._title(found)}, self._open(found)
            if found["item"] and found["item"]["lost"]:
                self.db.execute("UPDATE resource_items SET lost=0 WHERE id=?", (found["item"]["id"],))
                self._changed()
            if out:
                res.update(student=out["name"], now=self.state.clock())
                if self.state.clock() - out["out_at"] < JUST_NOW:
                    return {**res, "result": "still_out", "due_at": out["due_at"]}
                self._end(out["id"], "scan")
                self._changed()
                return {**res, "result": "item_returned"}
            code = found["item"]["code"] if found["item"] else found["resource"]["code"]
            return {**res, "result": "item", "code": code, "due": found["resource"]["due"], "counted": found["item"] is None}

    def move(self, found: dict, who: Student, action: Optional[str] = None) -> dict:
        """A student and an item together. action is "borrow" or "return" when it was tapped. When both were scanned it is None:
        that borrows, or for a counted resource returns the one the student already has."""
        period, name = who
        sid = self.state.ids.get(who, "")
        key, res = skey(period, name, sid), {"student": name, "period": period, "item": self._title(found), "now": self.state.clock()}
        r = found["resource"]
        with self.lock:
            if found["item"]:
                out = self._open(found)
                if out and out["skey"] != key:
                    return {**res, "result": "taken"}
            else:
                out = self._one("SELECT * FROM checkouts WHERE resource_id=? AND skey=? AND in_at IS NULL ORDER BY out_at", r["id"], key)
            if action == "return" or (out and action is None):
                if not out:
                    return {**res, "result": "not_yours"}
                self._end(out["id"], "tap" if action else "scan")
                self._changed()
                return {**res, "result": "item_returned"}
            if out:
                return {**res, "result": "still_out", "due_at": out["due_at"]}
            if self._one("SELECT COUNT(*) AS n FROM checkouts WHERE skey=? AND in_at IS NULL", key)["n"] >= int(self.state.settings["checkout_limit"]):
                return {**res, "result": "limit", "limit": int(self.state.settings["checkout_limit"])}
            if not found["item"] and self._one("SELECT COUNT(*) AS n FROM checkouts WHERE resource_id=? AND in_at IS NULL", r["id"])["n"] >= r["total"]:
                return {**res, "result": "all_out"}
            due = self.due_at(r["due"], period)
            self.db.execute("INSERT INTO checkouts(resource_id,item_id,item,skey,period,name,student_id,out_at,due_at) VALUES(?,?,?,?,?,?,?,?,?)",
                            (r["id"], found["item"]["id"] if found["item"] else None, res["item"], key, period, name, sid, self.state.clock(), due))
            self._changed()
            return {**res, "result": "borrowed", "due_at": due}

    def held_by(self, who: Student) -> List[dict]:
        """What a student has out, with the barcode that returns it."""
        key = skey(who[0], who[1], self.state.ids.get(who, ""))
        with self.lock:
            return self._all("SELECT c.item, c.due_at, COALESCE(i.code, r.code) AS code FROM checkouts c JOIN resources r ON r.id=c.resource_id "
                             "LEFT JOIN resource_items i ON i.id=c.item_id WHERE c.skey=? AND c.in_at IS NULL ORDER BY c.out_at", key)

    def mark_returned(self, ids: List[int]) -> int:
        """The teacher has the items in hand."""
        def work():
            return sum(self.db.execute("UPDATE checkouts SET in_at=?,ended_by='teacher' WHERE id=? AND in_at IS NULL",
                                       (self.state.clock(), i)).rowcount for i in ids)
        return self._write(work)

    # -- reading -------------------------------------------------------------
    def _row(self, c: dict) -> dict:
        end = c["in_at"] if c["in_at"] is not None else self.state.clock()
        status = "out" if c["in_at"] is None else "lost" if c["ended_by"] == "lost" else "returned"
        return {**{k: c[k] for k in ("id", "resource_id", "item_id", "item", "period", "name", "student_id", "out_at", "due_at", "in_at", "ended_by")},
                "status": status, "late": end > c["due_at"]}

    def out_now(self) -> List[dict]:
        with self.lock:
            return [self._row(c) for c in self._all("SELECT * FROM checkouts WHERE in_at IS NULL ORDER BY due_at, item")]

    def resources(self) -> List[dict]:
        """Everything the Resources page shows."""
        out: Dict[int, List[dict]] = {}
        for c in self.out_now():
            out.setdefault(c["resource_id"], []).append(c)
        with self.lock:
            rows = self._all("SELECT * FROM resources ORDER BY name COLLATE NOCASE")
            items: Dict[int, List[dict]] = {}
            for i in self._all("SELECT i.*, (SELECT MAX(id) FROM checkouts c WHERE c.item_id=i.id) AS last FROM resource_items i ORDER BY i.id"):
                last = self._one("SELECT name,period,out_at FROM checkouts WHERE id=?", i["last"]) if i["last"] else None
                items.setdefault(i["resource_id"], []).append({"id": i["id"], "code": i["code"], "label": i["label"], "lost": bool(i["lost"]), "last": last})
        for r in rows:
            r["items"], r["out"] = items.get(r["id"], []), out.get(r["id"], [])
            if r["kind"] != "counted":
                r["total"] = sum(not i["lost"] for i in r["items"])
        return rows

    def menu(self) -> List[dict]:
        """What the kiosk shows when students tap. No names: only what there is and what is out."""
        return [{"name": r["name"], "code": r["code"], "here": max(0, r["total"] - len(r["out"])), "total": r["total"], "counted": r["kind"] == "counted",
                 "items": [{"code": i["code"], "label": i["label"], "out": any(c["item_id"] == i["id"] for c in r["out"])} for i in r["items"] if not i["lost"]]}
                for r in self.resources() if r["total"]]

    def any(self) -> bool:
        with self.lock:
            return self._one("SELECT 1 FROM resources LIMIT 1") is not None

    def log(self, start=None, end=None, period=None, q=None, limit: Optional[int] = None, offset: int = 0) -> Tuple[List[dict], int]:
        lo, hi = day_bounds(start, end)
        sql, args = [], []
        for cond, v in (("out_at>=?", lo), ("out_at<?", hi), ("period=?", period)):
            if v:
                sql.append(cond); args.append(v)
        if q:
            sql.append("(name LIKE ? OR student_id LIKE ? OR item LIKE ?)"); args += [f"%{q}%"] * 3
        where = " WHERE " + " AND ".join(sql) if sql else ""
        with self.lock:
            total = self._one("SELECT COUNT(*) AS n FROM checkouts" + where, *args)["n"]
            page = " LIMIT ? OFFSET ?" if limit is not None else ""
            rows = self._all("SELECT * FROM checkouts" + where + " ORDER BY out_at DESC, id DESC" + page, *args, *([limit, offset] if page else []))
        return [self._row(c) for c in rows], total
