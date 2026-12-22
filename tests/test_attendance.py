import json
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from classroom.app import create_app
from classroom.db import TripLog, open_records
from classroom.schedule import Schedules, clean_schedules
from classroom.state import PassState

ROSTER = {"1": [{"name": "Ava Johnson", "id": "1234567"}, {"name": "Ben Carter", "id": "7654321"}],
          "2": [{"name": "Ava Johnson", "id": "1234567"}, {"name": "Cy Young", "id": "5555555"}]}
P = lambda a, b: {"start": a, "end": b}
SCHEDULES = [
    {"name": "Standard", "days_of_week": ["Monday", "Tuesday", "Thursday", "Friday"], "override_dates": [], "passing_minutes": 5,
     "periods": {"1": P("08:20", "09:10"), "2": P("09:15", "10:05")}},
    {"name": "Assembly", "days_of_week": [], "override_dates": ["2026-09-18"], "passing_minutes": 5,
     "periods": {"1": P("08:20", "09:00")}}]
MON = "2026-09-14"


class Clock:
    def __init__(self):
        self.at(MON, "08:00")

    def at(self, day, hhmm, sec=0):
        self.t = datetime.fromisoformat(f"{day}T{hhmm}:{sec:02d}").timestamp()

    def __call__(self):
        return self.t


@pytest.fixture
def room(tmp_path, monkeypatch):
    monkeypatch.delenv("CLASSROOM_ADMIN_PIN", raising=False)
    clock = Clock()
    state = PassState({}, 420, clock=clock)
    state.set_roster(ROSTER)
    app = create_app(state, settings_path=tmp_path / "s.json", log=TripLog(), roster_path=tmp_path / "r.json",
                     schedules=Schedules(tmp_path / "schedules.json", SCHEDULES))
    c = TestClient(app)
    c.put("/api/admin/settings", json={"identify": "scan"})
    c.clock, c.state = clock, state
    c.scan = lambda sid: c.post("/api/scan", json={"id": sid}).json()
    c.day = lambda d=MON: c.get(f"/api/admin/attendance/day?date={d}").json()
    return c


def status(day, period, name):
    return next(s["status"] for s in day["students"] if s["period"] == period and s["name"] == name)


# ------------------------------------------------------------------ schedules
def test_schedule_picks_override_then_weekday_then_nothing():
    s = Schedules(items=SCHEDULES)
    assert s.for_day(date(2026, 9, 14))["name"] == "Standard"
    assert s.for_day(date(2026, 9, 18))["name"] == "Assembly"      # a Friday with an override
    assert s.for_day(date(2026, 9, 19)) is None                    # Saturday
    assert s.meeting(datetime(2026, 9, 19, 8, 30)) == []


def test_meeting_covers_passing_time_through_the_last_minute():
    s = Schedules(items=SCHEDULES)
    at = lambda h, m: [c.period for c in s.meeting(datetime(2026, 9, 14, h, m, 59))]
    assert at(8, 14) == [] and at(8, 15) == ["1"] and at(9, 9) == ["1"]
    assert at(9, 10) == ["2", "1"]                                 # both: the closest start wins
    assert at(10, 5) == ["2"] and at(10, 6) == []


@pytest.mark.parametrize("change, words", [
    ({"name": ""}, "needs a name"), ({"days_of_week": ["Someday"]}, "not a day"), ({"override_dates": ["9/18"]}, "not a date"),
    ({"periods": {}}, "at least one class"), ({"periods": {"1": P("9:00", "8:00")}}, "not after"),
    ({"periods": {"1": P("late", "8:00")}}, "times must look like"), ({"passing_minutes": 99}, "0 to 60"),
    ({"name": "Other", "days_of_week": ["Monday"]}, "A day can only follow one schedule"),
    ({"name": "Other", "days_of_week": [], "override_dates": ["2026-09-18"]}, "A date can only follow one schedule")])
def test_bad_schedules_are_refused(change, words):
    with pytest.raises(ValueError, match=words):
        clean_schedules(SCHEDULES + [dict(SCHEDULES[0], name="Extra", days_of_week=[]) | change])


def test_schedules_save_and_reload(room, tmp_path):
    new = [dict(SCHEDULES[0], periods={"Period 3": P("8:00", "9:00")})]
    r = room.put("/api/admin/schedules", json={"schedules": new})
    assert r.status_code == 200 and r.json()["today"] == "Standard"
    assert Schedules(tmp_path / "schedules.json").items[0]["periods"] == {"3": {"name": "Period 3", "start": "08:00", "end": "09:00"}}
    assert room.put("/api/admin/schedules", json={"schedules": [{"name": "x"}]}).status_code == 422
    assert len(room.get("/api/admin/schedules").json()["schedules"]) == 1      # a bad save changes nothing


# ------------------------------------------------------------------ checking in
@pytest.mark.parametrize("when, sec, expected", [("08:15", 0, "on-time"), ("08:22", 59, "on-time"), ("08:23", 0, "tardy"),
                                                 ("08:44", 59, "tardy"), ("08:45", 0, "tardy-absent"), ("09:10", 30, "tardy-absent")])
def test_status_boundaries_match_catsv3(room, when, sec, expected):
    room.clock.at(MON, when, sec)
    r = room.scan("7654321")
    assert r["result"] == "checked_in" and r["status"] == expected and "7654321" not in json.dumps(r)


def test_thresholds_are_settings(room):
    room.put("/api/admin/settings", json={"on_time_minutes": "0", "tardy_absent_percent": "20"})
    room.clock.at(MON, "08:21"); assert room.scan("1234567")["status"] == "tardy"
    room.clock.at(MON, "08:30"); assert room.scan("7654321")["status"] == "tardy-absent"


def test_student_in_two_classes_gets_a_record_for_each(room):
    room.clock.at(MON, "08:18"); assert room.scan("1234567")["period"] == "1"
    room.clock.at(MON, "09:12"); assert room.scan("1234567")["period"] == "2"
    d = room.day()
    assert status(d, "1", "Ava Johnson") == status(d, "2", "Ava Johnson") == "on-time"


def test_wrong_class_unknown_id_and_no_class(room):
    room.clock.at(MON, "08:20")
    r = room.scan("5555555")
    assert r["result"] == "wrong_class" and "period 2" in r["message"]
    assert room.scan("0000000")["result"] == "not_found"
    room.put("/api/admin/settings", json={"hall_pass": "off"})
    room.clock.at(MON, "12:00"); assert room.scan("7654321")["result"] == "no_class"
    assert room.get("/api/admin/attendance/days").json()["days"] == []


def test_attendance_works_in_tap_mode_without_touching_the_pass(room):
    room.put("/api/admin/settings", json={"identify": "tap"})
    room.clock.at(MON, "08:20"); assert room.scan("7654321")["result"] == "checked_in"
    room.clock.at(MON, "08:40"); assert room.scan("7654321")["result"] == "already_in"
    assert room.state.out is None and room.state.queue == []


# ------------------------------------------------------------------ one scanner, two procedures
def test_first_scan_checks_in_then_scans_work_the_pass(room):
    room.clock.at(MON, "08:20"); assert room.scan("7654321")["result"] == "checked_in"
    room.clock.at(MON, "08:20", 5); assert room.scan("7654321")["result"] == "already_in"          # card read twice
    room.clock.at(MON, "08:25")
    r = room.scan("7654321")
    assert r["result"] == "closed" and "Passes open at 8:30 AM" in r["message"] and room.state.out is None
    room.clock.at(MON, "08:30"); assert room.scan("7654321")["result"] == "started"
    room.clock.at(MON, "08:35"); assert room.scan("1234567")["result"] == "checked_in"             # a late arrival, not a pass
    room.clock.at(MON, "09:05"); assert room.scan("7654321")["result"] == "returned"               # back in the closed minutes
    assert "last 10 minutes" in room.scan("7654321")["message"]


def test_pass_trip_is_logged_under_the_class_meeting_now(room):
    room.clock.at(MON, "09:15"); room.scan("1234567")
    room.clock.at(MON, "09:30"); assert room.scan("1234567")["result"] == "started"
    assert room.get("/api/admin/log").json()["rows"][0]["period"] == "2"


def test_check_in_still_works_while_passes_are_suspended(room):
    room.put("/api/admin/settings", json={"passes_suspended": "on"})
    room.clock.at(MON, "08:20"); assert room.scan("7654321")["result"] == "checked_in"
    room.clock.at(MON, "08:40"); assert room.scan("7654321")["result"] == "suspended"


def test_pass_window_in_tap_mode_and_when_set_to_zero(room):
    room.put("/api/admin/settings", json={"identify": "tap"})
    join = lambda: room.post("/api/queue", json={"period": "1", "student": "Ben Carter"})
    room.clock.at(MON, "08:16"); r = join()
    assert r.status_code == 409 and r.json()["reason"] == "closed"
    assert room.get("/api/state").json()["closed"]["minutes"] == 10
    room.put("/api/admin/settings", json={"pass_block_first": "0"})
    assert join().status_code == 200


def test_line_is_cleared_when_passes_close(room):
    room.clock.at(MON, "08:45"); room.state.tick()
    room.state.join("1", "Ben Carter")
    room.clock.at(MON, "08:59", 59); room.state.tick(); assert len(room.state.queue) == 1
    room.clock.at(MON, "09:00"); assert room.state.tick() and room.state.queue == []
    assert "line was cleared" in room.state.snapshot()["notice"]


def test_modules_switch_off(room):
    put = lambda **k: room.put("/api/admin/settings", json=k)
    assert put(attendance="off", hall_pass="off").status_code == 409
    room.clock.at(MON, "08:40")
    room.state.join("1", "Ben Carter")
    assert put(hall_pass="off").status_code == 200 and room.state.queue == []
    assert put(attendance="off").status_code == 409                          # never both
    assert room.scan("7654321")["result"] == "checked_in" and room.scan("7654321")["result"] == "already_in"
    assert room.post("/api/admin/queue/add", json={"period": "1", "student": "Ben Carter", "start": True}).status_code == 409
    assert put(hall_pass="on", attendance="off").status_code == 200
    assert room.scan("7654321")["result"] == "started"                       # exactly Desoto's behaviour
    assert put(hall_pass="off", attendance="on").status_code == 409          # someone is out


# ------------------------------------------------------------------ the teacher's view
def test_day_view_moves_from_expected_to_absent(room):
    room.clock.at(MON, "08:20"); d = room.day()
    assert d["schedule"] == "Standard" and d["current"] == "1" and d["counts"]["expected"] == 4
    room.clock.at(MON, "08:23"); room.scan("7654321"); d = room.day()
    assert (status(d, "1", "Ben Carter"), status(d, "1", "Ava Johnson"), status(d, "2", "Cy Young")) == ("tardy", "absent", "expected")


def test_past_days_keep_their_own_roster_and_skip_classes_that_did_not_meet(room):
    room.clock.at(MON, "08:20"); room.scan("7654321")
    room.state.set_roster({"1": [{"name": "New Kid", "id": "42"}]})
    room.clock.at("2026-09-15", "08:00")
    d = room.day()
    assert {(s["name"], s["status"]) for s in d["students"]} == {("Ben Carter", "on-time"), ("Ava Johnson", "absent")}
    t = room.get("/api/admin/attendance/trends").json()
    assert t["daily"] == [{"date": MON, "on-time": 1, "tardy": 0, "tardy-absent": 0, "absent": 1}] and len(t["students"]) == 2
    # Ben has left, but his old record can still be corrected
    assert room.post("/api/admin/attendance/mark", json={"date": MON, "period": "1", "name": "Ben Carter", "status": "tardy"}).status_code == 200
    assert status(room.day(), "1", "Ben Carter") == "tardy"


def test_teacher_marks_and_undoes(room):
    mark = lambda name, st, day=MON: room.post("/api/admin/attendance/mark", json={"date": day, "period": "1", "name": name, "status": st}).status_code
    room.clock.at(MON, "08:30"); at = room.scan("7654321")["at"]
    assert mark("Ben Carter", "on-time") == 200
    row = next(s for s in room.day()["students"] if s["name"] == "Ben Carter")
    assert row["status"] == "on-time" and row["at"] == at and row["method"] == "teacher"
    assert mark("Ben Carter", "absent") == 200 and status(room.day(), "1", "Ben Carter") == "absent"
    assert mark("Nobody", "tardy") == 404 and mark("Ben Carter", "late") == 422 and mark("Ben Carter", "tardy", "2027-01-01") == 422


def test_csv_export_and_detention(room):
    room.clock.at(MON, "08:30"); room.scan("7654321")
    lines = room.get("/api/admin/attendance.csv").text.lstrip("\ufeff").splitlines()
    assert lines[1:] == [f"{MON},1,Ava Johnson,1234567,,Absent,", f"{MON},1,Ben Carter,7654321,08:30,Tardy,scan"]
    det = room.post("/api/admin/detentions", json={"period": "1", "name": "Ben Carter", "reason": "3 tardies"}).json()["id"]
    room.post(f"/api/admin/detentions/{det}/served", json={})
    row = room.get("/api/admin/detentions").json()["rows"][0]
    assert row["reason"] == "3 tardies" and row["day"] == row["served_day"] == MON
    assert room.delete(f"/api/admin/detentions/{det}").status_code == 200 and room.delete(f"/api/admin/detentions/{det}").status_code == 404


def test_attendance_is_behind_the_pin_and_ids_stay_off_public_screens(tmp_path, monkeypatch):
    monkeypatch.setenv("CLASSROOM_ADMIN_PIN", "1234")
    clock = Clock(); clock.at(MON, "08:20")
    state = PassState({}, clock=clock); state.set_roster(ROSTER)
    c = TestClient(create_app(state, log=TripLog(), schedules=Schedules(items=SCHEDULES)))
    for method, url in [("get", "attendance/day"), ("get", "attendance/days"), ("get", "attendance/trends"), ("get", "attendance.csv"),
                        ("post", "attendance/mark"), ("get", "schedules"), ("put", "schedules"), ("get", "detentions"), ("post", "detentions")]:
        assert getattr(c, method)("/api/admin/" + url).status_code == 401, url
    c.post("/api/scan", json={"id": "1234567"})
    s = c.get("/api/state")
    assert s.json()["class"]["period"] == "1" and s.json()["attendance_version"] == 1 and "1234567" not in s.text


# ------------------------------------------------------------------ name, pages, old data
def test_the_name_comes_from_one_place(room, monkeypatch):
    monkeypatch.setattr("classroom.branding.APP_NAME", "Lintel & Co")
    for page in ("/", "/kiosk.html", "/display.html", "/admin.html", "/combo.html"):
        html = room.get(page).text
        assert "Lintel &amp; Co" in html and "{{" not in html and "Keel" not in html
    assert room.get("/nope.html").status_code == 404
    assert room.get("/dashboard", follow_redirects=False).headers["location"] == "/admin.html"


def test_desoto_trip_log_is_copied_and_left_alone(tmp_path):
    old = TripLog(tmp_path / "trips.db"); old.close_trip(old.open_trip("1", "Ava", "1", 1000, 420), 1100); old.db.close()
    before = (tmp_path / "trips.db").read_bytes()
    assert open_records(tmp_path).query()[1] == 1 and open_records(tmp_path).query()[1] == 1
    assert (tmp_path / "trips.db").read_bytes() == before
