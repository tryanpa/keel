"""Pairing a kiosk, and deciding which devices may be sent student names."""
from typing import Awaitable, Callable, Set

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel
from starlette.requests import HTTPConnection

from .auth import is_this_computer
from .kiosks import Kiosks

COOKIE_SECONDS = 400 * 24 * 3600     # the longest browsers allow; renewed each time the kiosk page opens
LOCAL_NAMES = ("localhost", "127.0.0.1", "::1")


def _cookie(conn: HTTPConnection) -> str:
    return f"classroom_kiosk_{conn.url.port or 80}"      # browsers share cookies between ports (see auth_api)


def kiosk_token(conn: HTTPConnection) -> str:
    return conn.cookies.get(_cookie(conn), "")


def is_own_screen(conn: HTTPConnection) -> bool:
    """A page opened as localhost on the computer that runs the server, which needs no pairing. The names are compared too,
    because any website open on that computer can also reach this address."""
    origin = conn.headers.get("origin")
    return (is_this_computer(conn.client.host if conn.client else "") and conn.url.hostname in LOCAL_NAMES
            and (origin is None or origin.split("://")[-1] == conn.headers.get("host")))


def remember_kiosk(conn: HTTPConnection, response: Response, token: str) -> None:
    response.set_cookie(_cookie(conn), token, max_age=COOKIE_SECONDS, httponly=True, samesite="strict", secure=conn.url.scheme == "https")


def kiosk_routes(app: FastAPI, admin: APIRouter, kiosks: Kiosks, connected: Callable[[], Set[int]],
                 broadcast: Callable[[], Awaitable[None]]) -> None:
    """`connected` returns the numbers of the paired kiosks that are open right now."""

    class Code(BaseModel):
        code: str

    @app.post("/api/kiosk/pair")
    def pair(body: Code, request: Request, response: Response):
        token = kiosks.pair(body.code, request.client.host if request.client else "")
        if token is None:
            raise HTTPException(403, "Code not recognized. It may have expired or already been used.")
        remember_kiosk(request, response, token)
        return {"ok": True}

    @admin.get("/kiosks")
    def get_kiosks():
        now = connected()
        return {"kiosks": [{**k, "connected": k["id"] in now} for k in kiosks.list()], "code": kiosks.code(), "now": kiosks.clock()}

    @admin.post("/kiosks/code")
    def new_code():
        return kiosks.new_code()

    @admin.delete("/kiosks/{number}")
    async def unpair(number: int):
        if not kiosks.unpair(number):
            raise HTTPException(404, "No such kiosk")
        await broadcast()        # its names disappear at once
        return {"ok": True}
