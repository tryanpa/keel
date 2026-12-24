"""Which devices are sent student names."""
import json
import os

import pytest
from fastapi.testclient import TestClient

from classroom.app import create_app
from classroom.auth import Auth
from classroom.db import TripLog
from classroom.kiosks import CODE_SECONDS, MAX_WRONG, Kiosks
from classroom.state import PassState
from conftest import PASSWORD

ROSTER = {"1": [{"name": "Ava Johnson", "id": "1234567"}, {"name": "Ben Carter", "id": "7654321"}]}
AVA = {"period": "1", "student": "Ava Johnson"}


class Room:
    def __init__(self, folder):
        self.now, self.folder = 1000.0, folder
        self.start()

    def start(self):
        """Also used again to restart the server."""
        self.state = PassState({})
        self.state.set_roster(ROSTER)
        auth = Auth(rounds=1)
        auth.set_password(PASSWORD)
        self.app = create_app(self.state, log=TripLog(), auth=auth, settings_path=self.folder / "settings.json",
                              kiosks=Kiosks(self.folder / "kiosks.json", clock=lambda: self.now))
        self.admin = self.device()
        self.admin.post("/api/auth/login", json={"password": PASSWORD})

    def device(self, address="10.0.0.5", host="room"):
        return TestClient(self.app, base_url=f"http://{host}:8000", client=(address, 5000))

    def tap(self, value="tap"):
        assert self.admin.put("/api/admin/settings", json={"identify": value}).status_code == 200

    def code(self):
        return self.admin.post("/api/admin/kiosks/code").json()["code"]

    def paired(self):
        d = self.device()
        assert enter(d, self.code()) == 200
        return d


def enter(c, code):
    return c.post("/api/kiosk/pair", json={"code": code}).status_code


def screen(c, role="?role=kiosk", **kw):
    with live(c, role, **kw) as ws:
        return ws.receive_json()


def live(c, role="?role=kiosk", **kw):
    return c.websocket_connect(str(c.base_url).replace("http", "ws") + "/ws" + role, **kw)      # the test client ignores base_url here


@pytest.fixture
def room(tmp_path):
    return Room(tmp_path)


def test_tapping_is_off_until_a_teacher_turns_it_on(room):
    assert room.state.scan_mode and screen(room.device())["roster"] is None


def test_only_a_paired_kiosk_gets_names_and_only_while_tapping(room):
    kiosk, other = room.paired(), room.device()
    assert screen(kiosk)["roster"] is None                       # scan mode: nobody needs them
    room.tap()
    assert screen(kiosk)["roster"] == {"1": ["Ava Johnson", "Ben Carter"]}
    room.admin.put("/api/admin/settings", json={"hall_pass": "off"})
    assert screen(kiosk)["roster"] is None                       # no pass, so nothing to tap
    room.admin.put("/api/admin/settings", json={"hall_pass": "on"})
    for blob in (screen(other), screen(other, ""), screen(kiosk, ""), other.get("/api/state").json(), kiosk.get("/api/state").json()):
        assert "Ava" not in json.dumps(blob) and "Ben" not in json.dumps(blob)


def test_who_is_out_or_in_line_still_reaches_every_screen(room):
    room.tap()
    assert room.paired().post("/api/queue", json=AVA).status_code == 200
    assert screen(room.device(), "")["queue"] == [AVA] and screen(room.device())["queue"] == [AVA]


def test_an_unpaired_device_cannot_use_or_probe_the_line(room):
    room.tap()
    kiosk, other = room.paired(), room.device()
    kiosk.post("/api/queue", json=AVA)
    for who in (AVA, {"period": "1", "student": "Nobody"}):      # the same answer, so it can't be used to test names
        r = other.post("/api/queue", json=who)
        assert r.status_code == 403 and "not paired" in r.json()["detail"]
    assert other.delete("/api/queue/1/Ava Johnson").status_code == 403 and room.state.queue
    assert kiosk.delete("/api/queue/1/Ava Johnson").status_code == 200 and not room.state.queue


def test_code_works_once_expires_and_is_replaced(room):
    first, second = room.code(), room.code()
    assert first == second or enter(room.device(), first) == 403
    second = room.code()
    assert enter(room.device(), second) == 200 and enter(room.device(), second) == 403
    late = room.code()
    room.now += CODE_SECONDS
    assert enter(room.device(), late) == 403 and room.admin.get("/api/admin/kiosks").json()["code"] is None
    assert enter(room.device(), "") == 403


def test_guessing_throws_the_code_away(room):
    code = room.code()
    wrong = "000000" if code != "000000" else "111111"
    assert {enter(room.device(f"10.0.1.{n}"), wrong) for n in range(MAX_WRONG)} == {403}
    assert enter(room.device(), code) == 403


def test_unpairing_hides_the_names_on_an_open_kiosk_at_once(room):
    room.tap()
    kiosk = room.paired()
    with live(kiosk) as ws:
        assert ws.receive_json()["roster"]
        listed = room.admin.get("/api/admin/kiosks").json()["kiosks"]
        assert [(k["id"], k["address"], k["connected"]) for k in listed] == [(1, "10.0.0.5", True)] and "hash" not in listed[0]
        assert room.admin.delete("/api/admin/kiosks/1").status_code == 200
        assert ws.receive_json()["roster"] is None
    assert room.admin.delete("/api/admin/kiosks/1").status_code == 404
    assert kiosk.post("/api/queue", json=AVA).status_code == 403


def test_pairing_survives_a_restart_and_the_file_holds_no_key(room):
    room.tap()
    kiosk = room.paired()
    token, path = kiosk.cookies["classroom_kiosk_8000"], room.folder / "kiosks.json"
    assert token not in path.read_text()
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    room.start()
    again = room.device()
    again.cookies.set("classroom_kiosk_8000", token)
    assert screen(again)["roster"]
    path.write_text("damaged")
    room.start()
    again = room.device()
    again.cookies.set("classroom_kiosk_8000", token)
    assert screen(again)["roster"] is None


def test_cookie_is_hidden_from_scripts_and_renewed_by_the_kiosk_page(room):
    d = room.device()
    cookie = d.post("/api/kiosk/pair", json={"code": room.code()}).headers["set-cookie"]
    assert "HttpOnly" in cookie and "samesite=strict" in cookie.lower() and cookie.startswith("classroom_kiosk_8000=")
    for url in ("/", "/kiosk.html"):
        assert "Max-Age=" in d.get(url).headers["set-cookie"] and "set-cookie" not in room.device().get(url).headers


def test_the_servers_own_screen_needs_no_pairing(room):
    room.tap()
    own = room.device("127.0.0.1", "localhost")
    assert screen(own, headers={"origin": "http://localhost:8000"})["roster"]
    assert own.post("/api/queue", json=AVA).status_code == 200
    # Another website open on that computer, by its own name or by pointing its name here:
    assert screen(own, headers={"origin": "http://elsewhere.example"})["roster"] is None
    assert screen(room.device("127.0.0.1", "elsewhere.example"))["roster"] is None
    # Another device that only claims the name:
    assert screen(room.device("10.0.0.9", "localhost"))["roster"] is None
