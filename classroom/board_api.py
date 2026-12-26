"""Web routes for the Classboard."""
import asyncio
from datetime import datetime
from typing import Awaitable, Callable, Optional

from fastapi import APIRouter, Body, FastAPI, HTTPException
from pydantic import BaseModel

from .board import Board
from .feed import Feed, FeedError
from .schedule import Schedules


class Website(BaseModel):
    on: bool
    address: str = ""
    count: int = 3


def board_routes(app: FastAPI, admin: APIRouter, board: Board, feed: Feed, schedules: Optional[Schedules], now: Callable[[], float],
                 broadcast: Callable[[], Awaitable[None]]) -> None:
    today = lambda: datetime.fromtimestamp(now()).date()

    @app.get("/api/classboard")
    def classboard():
        """Public: the day's bell schedule and what the teacher typed. No student is ever in it."""
        day = today()
        classes = schedules.classes(day) if schedules else []
        shown = board.showing(day)
        return {"date": day.isoformat(), **shown, "posts": shown["posts"] + feed.showing(),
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

    # posts from the teacher's website
    @admin.get("/feed")
    def get_feed():
        return feed.data

    @admin.put("/feed")
    async def put_feed(body: Website):
        try:
            feed.set(body.on, body.address, body.count)
        except FeedError as e:
            raise HTTPException(422, str(e))
        if feed.data["on"]:
            await asyncio.to_thread(feed.check)      # right away, so the teacher sees whether it works
        await broadcast()
        return get_feed()
