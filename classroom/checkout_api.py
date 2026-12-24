"""Admin endpoints for resource checkout, and the kiosk's words for it."""
from datetime import datetime
from typing import Awaitable, Callable, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .checkout import Checkout
from .exports import csv_response, safe


def due_text(due: str) -> str:
    return {"class": "Due back at the end of class", "day": "Due back today", "1": "Due back tomorrow"}.get(due) or f"Due back in {due} days"


def by_when(ts: float, now: float) -> str:
    """"by 11:05 AM" today, "by Thursday, January 7" on a later day. Midnight is the end of the day before."""
    due, d = datetime.fromtimestamp(ts), datetime.fromtimestamp(ts - 1)
    if due.strftime("%H:%M") != "00:00":
        return "by " + due.strftime("%I:%M %p").lstrip("0")
    return "today" if d.date() == datetime.fromtimestamp(now).date() else f"by {d.strftime('%A, %B')} {d.day}"


def checkout_message(r: dict) -> Optional[str]:
    """Words for the kiosk. Never includes a student's ID. None if this isn't a checkout result."""
    name, item, code = r.get("student", ""), r.get("item", ""), r["result"]
    if code == "item":
        return due_text(r["due"]) + "."
    if code == "borrowed":
        text = f"{name}, you have {item}. Bring it back {by_when(r['due_at'], r['now'])}."
    elif code == "item_returned":
        text = f"{item} is back. Thank you, {name}."
    elif code == "still_out":
        text = f"{name}, you have {item}. Bring it back {by_when(r['due_at'], r['now'])}."
    elif code == "taken":
        text = f"{item} is checked out to someone else. Please scan it again to return it first."
    elif code == "not_yours":
        text = f"{name}: {item} is not checked out to you."
    elif code == "limit":
        text = f"{name}: you already have {r['limit']} item{'' if r['limit'] == 1 else 's'}. Please return one first."
    elif code == "all_out":
        text = f"{name}: every {item} is checked out right now."
    elif code == "item_unknown":
        return "Item not recognized. Please see your teacher."
    elif code == "choose":
        return "What do you need?"
    else:
        return None
    return text + (" You are checked in too." if r.get("check_in") else "")


class NewResource(BaseModel):
    name: str
    kind: str
    count: int = 0
    due: str = "class"
    prefix: str = ""
    codes: List[str] = []


class ResourceList(BaseModel):
    text: str
    kind: str = "numbered"


class Edit(BaseModel):
    name: str
    due: str
    total: Optional[int] = None


class MoreItems(BaseModel):
    count: int = 0
    codes: List[str] = []


class Lost(BaseModel):
    lost: bool


class Returned(BaseModel):
    ids: List[int]


def checkout_routes(admin: APIRouter, co: Checkout, parse_range: Callable, kiosk_screens: Callable[[], dict],
                    broadcast: Callable[[], Awaitable[None]]) -> None:
    """`kiosk_screens` says how many kiosks are open and how many of those have a touch screen."""

    async def change(work: Callable):
        try:
            out = work()
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(422, str(e))
        await broadcast()
        return out

    @admin.get("/resources")
    def get_resources():
        return {"resources": co.resources()}

    @admin.post("/resources")
    async def add(body: NewResource):
        return {"id": await change(lambda: co.add(body.name, body.kind, body.count, body.due, body.prefix, body.codes))}

    @admin.post("/resources/list")
    async def add_list(body: ResourceList):
        if len(body.text) > 100_000:
            raise HTTPException(413, "That list is too long")
        if body.kind not in ("numbered", "counted"):
            raise HTTPException(422, "A list can only be numbered or counted")
        return {"added": await change(lambda: co.add_list(body.text, body.kind))}

    @admin.put("/resources/{rid}")
    async def edit(rid: int, body: Edit):
        await change(lambda: co.edit(rid, body.name, body.due, body.total))
        return {"ok": True}

    @admin.post("/resources/{rid}/items")
    async def add_items(rid: int, body: MoreItems):
        await change(lambda: co.add_items(rid, body.count, body.codes))
        return {"ok": True}

    @admin.delete("/resources/{rid}")
    async def remove(rid: int):
        await change(lambda: co.remove(rid))
        return {"ok": True}

    @admin.post("/resources/items/{item_id}/lost")
    async def lost(item_id: int, body: Lost):
        await change(lambda: co.set_lost(item_id, body.lost))
        return {"ok": True}

    @admin.delete("/resources/items/{item_id}")
    async def remove_item(item_id: int):
        await change(lambda: co.remove_item(item_id))
        return {"ok": True}

    @admin.get("/checkouts/out")
    def out_now():
        return {"rows": co.out_now()}

    @admin.post("/checkouts/return")
    async def mark_returned(body: Returned):
        return {"returned": await change(lambda: co.mark_returned(body.ids))}

    @admin.get("/checkouts")
    def get_log(start: Optional[str] = None, end: Optional[str] = None, period: Optional[str] = None,
                q: Optional[str] = None, limit: int = 100, offset: int = 0):
        parse_range(start, end)
        rows, total = co.log(start, end, period, q, limit=max(0, min(limit, 1000)), offset=max(0, offset))
        return {"rows": rows, "total": total}

    @admin.get("/checkouts.csv")
    def get_csv(start: Optional[str] = None, end: Optional[str] = None, period: Optional[str] = None, q: Optional[str] = None):
        parse_range(start, end)
        when = lambda ts: datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else ""
        rows = [[safe(r["item"]), safe(r["period"]), safe(r["name"]), safe(r["student_id"]), when(r["out_at"]), when(r["due_at"]), when(r["in_at"]),
                 r["status"], "yes" if r["late"] else "no", r["ended_by"] or ""] for r in co.log(start, end, period, q)[0]]
        return csv_response("checkouts.csv", ["Item", "Period", "Name", "Student ID", "Out", "Due", "In", "Status", "Late", "Ended by"], rows)

    @admin.get("/checkout/kiosks")
    def kiosks():
        return kiosk_screens()
