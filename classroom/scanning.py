"""One scanner for every procedure: decide what an ID scan means.

The first scan in a class checks the student in. After that, a scan asks for the hall pass (or returns it).
"""
from typing import Optional

from .attendance import Attendance
from .state import PassState

DOUBLE_SCAN = 10      # seconds after checking in when another scan is taken as the same card read twice


def handle_scan(state: PassState, attendance: Optional[Attendance], code: str) -> dict:
    passes = state.pass_on and state.scan_mode           # does a scan work the pass?
    if attendance is None or not attendance.on:
        return state.scan(code)
    if state.rate_limited():
        return {"result": "rate_limited"}
    hits = state.find_students(code)
    if not hits:
        if passes and not attendance.meeting():
            return state.scan(code)                      # no class: a plain pass scan (same answer for all when suspended)
        state.count_unknown()
        return {"result": "not_found"}
    if passes and state.out and state.out.student in hits:
        return state.scan(code)                          # coming back always works
    cls = attendance.meeting({p for p, _ in hits})
    if cls is None:
        if attendance.meeting():                         # a class is meeting, but not one of theirs
            return {"result": "wrong_class", "student": hits[0][1], "period": hits[0][0], "enrolled": [p for p, _ in hits]}
        return state.scan(code) if passes else {"result": "no_class", "student": hits[0][1], "period": hits[0][0]}
    who = next(h for h in hits if h[0] == cls.period)
    rec = attendance.check_in(who[1], state.ids.get(who, ""), cls)
    seen = {"student": who[1], "period": who[0], "status": rec["status"], "at": rec["at"]}
    if rec["new"]:
        return {**seen, "result": "checked_in"}
    if not passes or (rec["at"] and state.clock() - rec["at"] < DOUBLE_SCAN):
        return {**seen, "result": "already_in"}
    return state.scan(code, prefer=who)
