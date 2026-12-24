"""One scanner for every procedure: decide what a scan means.

The first ID scan in a class checks the student in. After that, an ID scan asks for the hall pass (or returns it).
With resource checkout on, the barcode of an item comes before the ID: the item is scanned, then the ID of whoever borrows it.
An item that is out only has to be scanned to return it. If the kiosk also lets students tap, an ID scan that would have asked for
the pass asks "what do you need?" instead.
"""
from typing import Optional

from .attendance import Attendance
from .checkout import Checkout
from .state import PassState, Student

DOUBLE_SCAN = 10      # seconds after checking in when another scan is taken as the same card read twice


def handle_scan(state: PassState, attendance: Optional[Attendance], code: str, checkout: Optional[Checkout] = None,
                item: Optional[str] = None, action: Optional[str] = None) -> dict:
    """`item` is the barcode scanned or tapped before this ID. `action` is what the student tapped: "pass", "borrow" or "return"."""
    if checkout is not None and checkout.on:
        if state.rate_limited():
            return {"result": "rate_limited"}
        found = checkout.find(code)
        if found:                                        # also when an ID was expected: they picked up a different item
            return checkout.scan_item(found)
        if item is not None:
            return _with_item(state, attendance, checkout, code, item, action)
        if checkout.tap and checkout.any() and action != "pass":
            return _scan_id(state, attendance, code, checkout)
    return _scan_id(state, attendance, code, None, chosen=action == "pass")


def _with_item(state: PassState, attendance: Attendance, checkout: Checkout, code: str, item: str, action: Optional[str]) -> dict:
    found, hits = checkout.find(item), state.find_students(code)
    if found is None:
        return {"result": "item_unknown"}
    if not hits:
        state.count_unknown()
        return {"result": "not_found"}
    cls = attendance.meeting({p for p, _ in hits})
    who = next((h for h in hits if cls and h[0] == cls.period), hits[0])
    r = checkout.move(found, who, action)
    if attendance.on and cls:                            # their ID was scanned in class, so it counts as arriving too
        rec = attendance.check_in(who[1], state.ids.get(who, ""), cls)
        if rec["new"]:
            r["check_in"] = {"status": rec["status"], "at": rec["at"]}
    return r


def _ask(state: PassState, checkout: Checkout, who: Student) -> Optional[dict]:
    """The choices for a student, or None when the scan can only mean the pass: they are out, or it is their turn."""
    passes = state.pass_on and state.scan_mode
    if passes and ((state.out and state.out.student == who) or (not state.out and state.queue[:1] == [who] and not state.blocked_reason(who))):
        return None
    hall = None
    if passes:
        hall = {"blocked": state.blocked_reason(who), "waiting": who in state.queue, "busy": bool(state.out or state.queue),
                "remaining": state.bank_row(who)["remaining"] if state.bank_on else None}
    return {"result": "choose", "student": who[1], "period": who[0], "pass": hall, "held": checkout.held_by(who), "resources": checkout.menu()}


def _scan_id(state: PassState, attendance: Optional[Attendance], code: str, checkout: Optional[Checkout], chosen: bool = False) -> dict:
    """`checkout` is given when the kiosk should ask what the student needs. `chosen`: they were asked, and tapped the hall pass."""
    passes = state.pass_on and state.scan_mode           # does a scan work the pass?

    def the_pass(prefer: Optional[Student] = None) -> dict:
        who = state.find_student(code, prefer) if checkout else None
        return (_ask(state, checkout, who) if who else None) or state.scan(code, prefer=prefer)

    if attendance is None or not attendance.on:
        return the_pass()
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
        return the_pass() if passes or checkout else {"result": "no_class", "student": hits[0][1], "period": hits[0][0]}
    who = next(h for h in hits if h[0] == cls.period)
    rec = attendance.check_in(who[1], state.ids.get(who, ""), cls)
    seen = {"student": who[1], "period": who[0], "status": rec["status"], "at": rec["at"]}
    if rec["new"]:
        return {**seen, "result": "checked_in"}
    if not (passes or checkout) or (not chosen and rec["at"] and state.clock() - rec["at"] < DOUBLE_SCAN):
        return {**seen, "result": "already_in"}
    return the_pass(who)
