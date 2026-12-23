"""Admin endpoints for attendance, bell schedules and detention, and the kiosk's words for a check-in."""
from datetime import date, datetime
from typing import Any, Awaitable, Callable, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .attendance import Attendance
from .exports import csv_response, safe

LABELS = {"on-time": "On time", "tardy": "Tardy", "tardy-absent": "Tardy-absent", "absent": "Absent", "expected": "Not yet"}


def check_in_message(r: dict, clock_text: Callable[[float], str]) -> Optional[str]:
    """Words for the kiosk. Never includes the ID. None if this isn't an attendance result."""
    name = r.get("student", "")
    if r["result"] == "checked_in":
        # The kiosk shows the status in large type above this.
        return f"{name}, checked in at {clock_text(r['at'])}." + (" Please see your teacher." if r["status"] == "tardy-absent" else "")
    if r["result"] == "already_in":
        return f"{name}: you are already checked in" + (f" ({clock_text(r['at'])})." if r["at"] else ".")
    if r["result"] == "wrong_class":
        ps = r["enrolled"]
        return f"{name}: this isn't your class. You are in period {' and '.join(ps)}."
    if r["result"] == "no_class":
        return f"{name}: no class is open for check-in right now."
    return None


def _day(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise HTTPException(422, "Dates must be YYYY-MM-DD")


class Mark(BaseModel):
    date: str
    period: str
    name: str
    status: str


class ScheduleList(BaseModel):
    schedules: List[Any]


class NewDetention(BaseModel):
    period: str
    name: str
    reason: str = ""


class Served(BaseModel):
    served: bool = True


def attendance_routes(admin: APIRouter, att: Attendance, known: Callable[[str, str], str],
                      broadcast: Callable[[], Awaitable[None]]) -> None:
    """Add the routes to the password-protected admin router. `known` returns a rostered student's ID or raises 404."""

    def today() -> str:
        return att.now().date().isoformat()

    @admin.get("/attendance/day")
    def get_day(date: Optional[str] = None):
        return {**att.day(_day(date) or today()), "today": today()}

    @admin.get("/attendance/days")
    def get_days():
        return {"days": att.days(), "today": today()}

    @admin.post("/attendance/mark")
    async def mark(body: Mark):
        day = _day(body.date) or today()
        # Someone who has left the roster can still be corrected on the days they were on it.
        row = next((r for r in att.records(day, day, body.period) if r["name"] == body.name), None)
        sid = row["id"] if row else known(body.period, body.name)
        try:
            att.mark(day, body.period, body.name, sid, body.status)
        except ValueError as e:
            raise HTTPException(422, str(e))
        await broadcast()
        return {"ok": True}

    @admin.get("/attendance/trends")
    def get_trends(start: Optional[str] = None, end: Optional[str] = None, period: Optional[str] = None):
        return att.trends(_day(start), _day(end), period)

    @admin.get("/attendance.csv")
    def get_csv(start: Optional[str] = None, end: Optional[str] = None, period: Optional[str] = None):
        rows = [[r["day"], safe(r["period"]), safe(r["name"]), safe(r["id"]),
                 datetime.fromtimestamp(r["at"]).strftime("%H:%M") if r["at"] else "", LABELS[r["status"]], r["method"] or ""]
                for r in att.records(_day(start), _day(end), period)]
        return csv_response("attendance.csv", ["Date", "Period", "Name", "Student ID", "Checked in", "Status", "Recorded by"], rows)

    @admin.get("/schedules")
    def get_schedules():
        cur = att.schedules.for_day(att.now().date())
        return {"schedules": att.schedules.items, "today": cur["name"] if cur else None}

    @admin.put("/schedules")
    async def put_schedules(body: ScheduleList):
        try:
            att.schedules.replace(body.schedules)
        except ValueError as e:
            raise HTTPException(422, str(e))
        att.version += 1
        await broadcast()
        return get_schedules()

    @admin.get("/detentions")
    def get_detentions():
        return {"rows": att.detentions()}

    @admin.post("/detentions")
    def add_detention(body: NewDetention):
        return {"id": att.add_detention(body.period, body.name, known(body.period, body.name), body.reason.strip()[:200])}

    @admin.post("/detentions/{det_id}/served")
    def serve_detention(det_id: int, body: Served):
        if not att.serve_detention(det_id, body.served):
            raise HTTPException(404, "No such detention")
        return {"ok": True}

    @admin.delete("/detentions/{det_id}")
    def remove_detention(det_id: int):
        if not att.remove_detention(det_id):
            raise HTTPException(404, "No such detention")
        return {"ok": True}
