"""Endpoints for streaks and badges: a student's own card at the kiosk, and the teacher's page."""
from typing import Callable, Optional

from fastapi import APIRouter, FastAPI, HTTPException
from pydantic import BaseModel

from .acknowledge import Acknowledge
from .bank import skey
from .state import PassState


class CardScan(BaseModel):
    id: str


class Mention(BaseModel):
    period: str
    name: str
    badge: str
    told: bool = True


def acknowledge_routes(app: FastAPI, admin: APIRouter, ack: Acknowledge, state: PassState, known: Callable[[str, str], str]) -> None:
    """`known` returns a rostered student's ID or raises 404."""

    @app.post("/api/my-streaks")
    def my_streaks(body: CardScan):
        """A student scanned their ID to see their own streaks. It checks nobody in and never touches the pass."""
        if not ack.on:
            raise HTTPException(403, "Streaks and badges are turned off in Settings")
        if len(body.id) > 200:
            raise HTTPException(422, "Too long")
        if state.rate_limited():
            raise HTTPException(429, "Too many unrecognized scans. Please wait a minute or see your teacher.")
        hits = state.find_students(body.id)
        if not hits:
            state.count_unknown()
            raise HTTPException(404, "ID not recognized. Please see your teacher.")
        cls = ack.att.meeting({p for p, _ in hits}) if ack.att.on else None
        period, name = next((h for h in hits if cls and h[0] == cls.period), hits[0])
        sid = state.ids.get((period, name), "")
        # They may think this scan checked them in, so the card says when it still has to be done.
        waiting = bool(cls) and not ack.att.is_checked_in(cls.start.date().isoformat(), period, skey(period, name, sid))
        return {**ack.card(period, name, sid), "check_in_first": waiting}

    @admin.get("/acknowledgments")
    def get_all(period: Optional[str] = None):
        students = ack.students(period or None)
        return {"students": students, "mention": ack.to_mention(students) if ack.on else [], "procedures": ack.procedures()}

    @admin.get("/acknowledgments/student")
    def get_one(period: str, name: str):
        return ack.card(period, name, known(period, name))

    @admin.post("/acknowledgments/mention")
    def mention(body: Mention):
        try:
            ack.mention(body.period, body.name, known(body.period, body.name), body.badge, body.told)
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"ok": True}
