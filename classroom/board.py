"""What the teacher puts on the classroom dashboard: calendar items, announcements and the steps for coming in.

Kept in board.json. The whole class reads the dashboard, so nothing about a student belongs here.
"""
import copy
import json
from datetime import date
from pathlib import Path
from typing import List, Optional

DEFAULT = {"events": [], "posts": [], "entry": ["Scan your ID", "Take your seat"]}
LIMITS = {"events": 100, "posts": 10, "entry": 5}
EVENT_LENGTH, TITLE_LENGTH, POST_LENGTH, STEP_LENGTH = 45, 80, 200, 60


def _text(value, most: int, what: str) -> str:
    s = " ".join(str(value or "").split())
    if len(s) > most:
        raise ValueError(f"{what}: use {most} characters or fewer")
    return s


def _date(value, what: str) -> str:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ValueError(f"{what}: choose a date")


def clean_board(data) -> dict:
    """Check the dashboard's content and return it in standard form. Raises ValueError with a message for the teacher."""
    if not isinstance(data, dict):
        raise ValueError("Expected the dashboard's content")
    lists = {}
    for key, most in LIMITS.items():
        lists[key] = data.get(key) or []
        if not isinstance(lists[key], list):
            raise ValueError("Expected the dashboard's content")
        if len(lists[key]) > most:
            raise ValueError(f"That is too many. The most is {most}.")
    if not all(isinstance(x, dict) for x in lists["events"] + lists["posts"]):
        raise ValueError("Expected the dashboard's content")
    events, posts = [], []
    for e in lists["events"]:
        text = _text(e.get("text"), EVENT_LENGTH, "Calendar item")
        if not text:
            raise ValueError("Every calendar item needs a description")
        events.append({"date": _date(e.get("date"), text), "text": text})
    for p in lists["posts"]:
        title = _text(p.get("title"), TITLE_LENGTH, "Announcement title")
        if not title:
            raise ValueError("Every announcement needs a title")
        posts.append({"title": title, "text": _text(p.get("text"), POST_LENGTH, title),
                      "until": _date(p["until"], title) if p.get("until") else ""})
    steps = [_text(s, STEP_LENGTH, "Entry step") for s in lists["entry"]]
    return {"events": sorted(events, key=lambda e: e["date"]), "posts": posts, "entry": [s for s in steps if s]}


class Board:
    def __init__(self, path: Optional[Path] = None):
        self.path, self.version = path, 0
        saved = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else copy.deepcopy(DEFAULT)
        self.content = clean_board(saved)

    def replace(self, data, today: date) -> None:
        """Save new content. Calendar items that are already over are dropped."""
        content = clean_board(data)
        content["events"] = [e for e in content["events"] if e["date"] >= today.isoformat()]
        self.content = content
        self.version += 1
        if self.path:
            tmp = self.path.with_suffix(".tmp")          # never leave a half-written file behind
            tmp.write_text(json.dumps(content, indent=1), encoding="utf-8")
            tmp.replace(self.path)

    def showing(self, today: date, most_events: int = 5) -> dict:
        """What belongs on the screen today."""
        iso = today.isoformat()
        events: List[dict] = [e for e in self.content["events"] if e["date"] >= iso]
        return {"events": events[:most_events], "entry": self.content["entry"],
                "posts": [{"title": p["title"], "text": p["text"]} for p in self.content["posts"] if not p["until"] or p["until"] >= iso]}
