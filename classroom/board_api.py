"""Web routes for the classroom dashboard."""
from datetime import datetime
from typing import Awaitable, Callable, Optional

from fastapi import APIRouter, Body, FastAPI, HTTPException

from .board import Board
from .schedule import Schedules


def board_routes(app: FastAPI, admin: APIRouter, board: Board, schedules: Optional[Schedules], now: Callable[[], float],
                 broadcast: Callable[[], Awaitable[None]]) -> None:
    today = lambda: datetime.fromtimestamp(now()).date()

    @app.get("/api/dashboard")
    def dashboard():
        """Public: the day's bell schedule and what the teacher typed. No student is ever in it."""
        day = today()
        classes = schedules.classes(day) if schedules else []
        return {"date": day.isoformat(), **board.showing(day),
                "classes": [{"name": c.label, "opens": c.opens.timestamp(), "start": c.start.timestamp(), "end": c.end.timestamp()}
                            for c in classes]}

    @admin.get("/board")
    def get_board():
        return {**board.content, "today": today().isoformat()}

    @admin.put("/board")
    async def put_board(data: dict = Body(...)):
        try:
            board.replace(data, today())
        except ValueError as e:
            raise HTTPException(422, str(e))
        await broadcast()
        return get_board()
