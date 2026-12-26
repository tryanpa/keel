"""The Classboard: what the teacher types, and what the screen is sent."""
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from classroom.app import create_app
from classroom.board import Board, clean_board
from classroom.db import TripLog
from classroom.schedule import Schedules
from classroom.state import PassState
from conftest import teacher

NOW = datetime(2027, 1, 12, 10, 12)       # a Tuesday
DAY = {"name": "Standard", "days_of_week": ["Tuesday"], "periods": {"3": {"name": "Period 3", "start": "09:50", "end": "10:40"}}}
CONTENT = {"events": [{"date": "2027-01-14", "text": "Outline due"}, {"date": "2027-01-12", "text": "Club sign-ups"}, {"date": "2027-01-11", "text": "Over"}],
           "posts": [{"title": "Bring your outline", "text": "One page."}, {"title": "Old news", "until": "2027-01-11"}],
           "entry": ["Scan your ID", " "]}


def room(path=None):
    state = PassState({}, clock=NOW.timestamp)
    state.set_roster({"3": [{"name": "Ava Johnson", "id": "1234567"}]})
    return teacher(state, log=TripLog(), schedules=Schedules(items=[DAY]), board=Board(path))


def test_classboard_shows_today_and_what_is_current(tmp_path):
    c = room(tmp_path / "board.json")
    before = c.get("/api/state").json()["classboard_version"]
    assert c.put("/api/admin/board", json=CONTENT).status_code == 200
    assert c.get("/api/state").json()["classboard_version"] > before
    d = c.get("/api/classboard").json()
    assert d["date"] == "2027-01-12"
    assert [e["text"] for e in d["events"]] == ["Club sign-ups", "Outline due"]
    assert d["posts"] == [{"title": "Bring your outline", "text": "One page."}]
    assert d["entry"] == ["Scan your ID"]
    assert [(x["name"], x["start"]) for x in d["classes"]] == [("Period 3", datetime(2027, 1, 12, 9, 50).timestamp())]
    again = Board(tmp_path / "board.json")                 # after a restart
    assert len(again.content["posts"]) == 2 and again.showing(date(2027, 1, 12))["posts"] == d["posts"]


def test_classboard_is_public_but_holds_no_student_and_only_the_teacher_can_change_it():
    c = room()
    c.cookies.clear()
    r = c.get("/api/classboard")
    assert r.status_code == 200 and "Ava" not in r.text and "1234567" not in r.text
    assert c.get("/classboard.html").status_code == 200
    assert c.put("/api/admin/board", json=CONTENT).status_code == 401
    assert c.get("/api/admin/board").status_code == 401


def test_style_is_a_setting_every_screen_is_told():
    c = room()
    assert c.get("/api/state").json()["settings"]["classboard_style"] == "classic"
    assert c.put("/api/admin/settings", json={"classboard_style": "signal"}).status_code == 200
    assert c.get("/api/state").json()["settings"]["classboard_style"] == "signal"
    assert c.put("/api/admin/settings", json={"classboard_style": "disco"}).status_code == 422


def test_classboard_works_with_nothing_set_up():
    d = TestClient(create_app(PassState({}))).get("/api/classboard").json()
    assert d["classes"] == [] and d["events"] == [] and d["entry"]


@pytest.mark.parametrize("bad", [
    [], {"events": "x"}, {"events": ["x"]}, {"events": [{"date": "2027-01-14", "text": ""}]}, {"events": [{"date": "soon", "text": "Quiz"}]},
    {"posts": [{"title": ""}]}, {"posts": [{"title": "x" * 81}]}, {"posts": [{"title": "Hi", "until": "later"}]}, {"entry": ["x"] * 6}])
def test_mistakes_are_refused(bad):
    with pytest.raises(ValueError):
        clean_board(bad)
