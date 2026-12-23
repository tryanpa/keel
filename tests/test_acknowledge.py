import json
from datetime import date, timedelta

import pytest

from classroom.acknowledge import tally
from test_attendance import MON, room  # noqa: F401  (the room fixture)

AVA, BEN = "1234567", "7654321"
ME = {"period": "1", "name": "Ava Johnson"}


def school_days(n, start=MON):
    d, out = date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() in (0, 1, 3, 4) and d.isoformat() != "2026-09-18":      # the days with a Standard schedule
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def arrive(room, day, hhmm="08:19", sid=AVA):
    room.clock.at(day, hhmm)
    return room.scan(sid)


def trip(room, day, seconds, hhmm="08:35"):
    room.clock.at(day, hhmm)
    assert room.scan(AVA)["result"] == "started"
    room.clock.t += seconds
    return room.scan(AVA)


def mine(room, sid=AVA):
    return room.post("/api/my-streaks", json={"id": sid})


def test_tally_counts_a_day_once_and_keeps_badges_after_a_break():
    t = tally("attendance", [(str(i), True) for i in range(5)] + [("5", False), ("6", True), ("6", True)])
    assert (t.streak, t.best, t.total) == (1, 5, 6) and t.earned == {"on-time-5": "4"}


def test_streak_grows_and_the_fifth_day_earns_a_badge(room):
    got = [arrive(room, d)["praise"] for d in school_days(5)]
    assert got[0] is None and got[1] == {"text": "That's 2 days in a row.", "badges": []}
    assert got[4]["text"] == "That's 5 days in a row." and [b["name"] for b in got[4]["badges"]] == ["First Week"]


def test_tardy_ends_a_streak_without_a_word_and_an_absence_does_not(room):
    d = school_days(5)
    arrive(room, d[0]); arrive(room, d[1])
    arrive(room, d[2], sid=BEN)                                    # Ava is absent
    assert arrive(room, d[3])["praise"]["text"] == "That's 3 days in a row."
    r = arrive(room, d[4], "08:30")
    assert r["status"] == "tardy" and r["praise"] is None and "streak" not in json.dumps(r).lower()
    p = mine(room).json()["procedures"]["attendance"]
    assert p == {"streak": 0, "best": 3, "total": 3}


def test_correcting_a_record_corrects_the_streak(room):
    d = school_days(3)
    arrive(room, d[0]); arrive(room, d[1], "08:30"); arrive(room, d[2])
    assert mine(room).json()["procedures"]["attendance"]["streak"] == 1
    room.post("/api/admin/attendance/mark", json={"date": d[1], "status": "on-time", **ME})
    assert mine(room).json()["procedures"]["attendance"]["streak"] == 3


def test_pass_streak_counts_once_a_day_and_ends_when_late(room):
    d = school_days(6)
    for day in d:
        arrive(room, day)
    assert trip(room, d[0], 300)["praise"] is None                 # the first day says nothing yet
    assert trip(room, d[1], 300)["praise"]["text"] == "Back on time 2 pass days in a row."
    assert trip(room, d[1], 300, "08:45")["praise"] is None         # a second trip that day adds nothing
    assert trip(room, d[2], 440)["praise"] is None                 # 20 seconds over: neither counts nor ends it
    assert [b["name"] for b in trip(room, d[3], 300)["praise"]["badges"]] == ["Boomerang"]
    assert trip(room, d[4], 500)["praise"] is None
    assert mine(room).json()["procedures"]["hall_pass"] == {"streak": 0, "best": 3, "total": 3}


def test_a_trip_the_teacher_ended_does_not_count(room):
    arrive(room, MON); room.clock.at(MON, "08:35"); room.scan(AVA)
    room.clock.t += 3000
    room.post("/api/admin/pass/return")
    assert mine(room).json()["procedures"]["hall_pass"] == {"streak": 0, "best": 0, "total": 0}


def test_tap_mode_return_shows_on_the_kiosk_only(room):
    room.put("/api/admin/settings", json={"identify": "tap"})
    for day in school_days(2):
        room.clock.at(day, "08:35")
        room.post("/api/queue", json={"period": "1", "student": "Ava Johnson"})
        room.post("/api/sim/docked", json={"docked": False}); room.clock.t += 60
        room.post("/api/sim/docked", json={"docked": True})
    assert room.state.snapshot(kiosk=True)["praise_notice"]["text"] == "Back on time 2 pass days in a row."
    assert room.state.snapshot()["praise_notice"] is None
    room.clock.t += 21; room.state.tick()
    assert room.state.snapshot(kiosk=True)["praise_notice"] is None


def test_own_card_records_nothing_and_never_shows_the_id(room):
    room.clock.at(MON, "08:19")
    r = mine(room)
    assert r.json()["check_in_first"] is True and AVA not in r.text
    assert room.scan(AVA)["result"] == "checked_in" and mine(room).json()["check_in_first"] is False
    room.clock.at(MON, "09:16")
    assert mine(room).json()["period"] == "2"                      # the class meeting now
    assert mine(room, "0000000").status_code == 404 and room.state.out is None


def test_own_card_shares_the_guessing_limit(room):
    codes = [mine(room, f"99{i}").status_code for i in range(21)]
    assert codes[0] == 404 and codes[-1] == 429 and room.scan(AVA)["result"] == "rate_limited"


def test_teacher_list_and_mentions(room):
    days = school_days(5)
    for d in days:
        arrive(room, d)
    get = lambda: room.get("/api/admin/acknowledgments?period=1").json()
    r = get()
    ava = next(s for s in r["students"] if s["name"] == "Ava Johnson")
    assert ava["attendance"] == {"streak": 5, "best": 5, "total": 5} and len(r["students"]) == 2
    assert [(m["name"], m["badge"]["key"], m["badge"]["on"]) for m in r["mention"]] == [("Ava Johnson", "on-time-5", days[-1])]
    say = lambda **k: room.post("/api/admin/acknowledgments/mention", json={**ME, "badge": "on-time-5", **k}).status_code
    assert say() == 200 and get()["mention"] == []
    assert say(told=False) == 200 and len(get()["mention"]) == 1
    assert say(badge="nope") == 422 and say(name="Nobody") == 404
    room.clock.t += 7 * 86400
    assert get()["mention"] == []                                  # old news


def test_teacher_pages_need_the_pin(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from classroom.app import create_app
    from classroom.db import TripLog
    from classroom.state import PassState
    monkeypatch.setenv("CLASSROOM_ADMIN_PIN", "42")
    c = TestClient(create_app(PassState({}), log=TripLog()))
    assert c.get("/api/admin/acknowledgments").status_code == 401
    assert c.get("/api/admin/acknowledgments/student?period=1&name=x").status_code == 401


def test_class_goal_is_public_but_has_no_names_or_absences(room):
    d = school_days(2)
    goal = lambda: room.get("/api/state").json()["class_goal"]
    room.clock.at(d[0], "08:19")
    assert goal() is None                                          # nobody has checked in this week
    room.scan(AVA)
    assert goal() == {"class": "Period 1", "percent": 100, "target": 90}       # Ben is absent: not counted
    arrive(room, d[1], "08:30"); room.scan(BEN)
    assert goal()["percent"] == 33
    room.clock.at(d[1], "12:00"); assert goal() is None             # no class
    room.clock.at("2026-09-21", "08:19"); assert goal() is None     # a new week starts over
    room.clock.at(d[1], "08:40")
    room.put("/api/admin/settings", json={"class_goal": "0"}); assert goal() is None


def test_turning_it_off_hides_everything(room):
    d = school_days(2)
    arrive(room, d[0])
    room.put("/api/admin/settings", json={"acknowledge": "off"})
    assert arrive(room, d[1])["praise"] is None
    assert mine(room).status_code == 403 and room.get("/api/state").json()["class_goal"] is None


@pytest.mark.parametrize("off, left", [("attendance", ["hall_pass"]), ("hall_pass", ["attendance"])])
def test_a_procedure_that_is_off_has_no_streaks(room, off, left):
    arrive(room, MON)
    room.put("/api/admin/settings", json={off: "off"})
    card = mine(room).json()
    assert list(card["procedures"]) == left and {b["procedure"] for b in card["badges"]} == set(left)
