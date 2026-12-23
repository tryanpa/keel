import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from classroom.app import create_app
from classroom.auth import MAX_WRONG, SESSION_SECONDS, WRONG_WINDOW, Auth, problem_with
from classroom.db import TripLog
from classroom.state import PassState
from conftest import PASSWORD

NEW = "copper lantern 7"


class Room:
    def __init__(self, path, pin=""):
        self.now = 1000.0
        self.auth = Auth(path, pin=pin, rounds=1, clock=lambda: self.now)
        self.app = create_app(PassState({}), log=TripLog(), auth=self.auth)

    def device(self, address="10.0.0.5", port=8000):
        return TestClient(self.app, base_url=f"http://room:{port}", client=(address, 5000))


def login(c, password=PASSWORD):
    return c.post("/api/auth/login", json={"password": password}).status_code


def inside(c):
    return c.get("/api/admin/ping").status_code == 200


@pytest.fixture
def path(tmp_path):
    return tmp_path / "password.json"


@pytest.fixture
def room(path):
    r = Room(path)
    r.auth.set_password(PASSWORD)
    return r


def test_first_password_can_only_be_created_on_the_server_itself(path):
    r = Room(path)
    other, own = r.device(), r.device("127.0.0.1")
    assert other.get("/api/auth").json() == {"signed_in": False, "setup": "elsewhere"} and not inside(other)
    assert other.post("/api/auth/setup", json={"password": PASSWORD}).status_code == 403 and not r.auth.is_set
    assert login(other, "") == 409
    assert own.get("/api/auth").json()["setup"] == "here"
    assert own.post("/api/auth/setup", json={"password": "short"}).status_code == 422 and not r.auth.is_set
    assert own.post("/api/auth/setup", json={"password": PASSWORD}).status_code == 200 and inside(own)
    assert own.post("/api/auth/setup", json={"password": NEW}).status_code == 409          # only the first one
    assert login(other) == 200 and inside(other)


def test_an_old_pin_is_asked_for_once_from_any_computer(path):
    r = Room(path, pin="1234")
    c = r.device()
    assert c.get("/api/auth").json()["setup"] == "pin" and not inside(c)
    assert c.get("/api/admin/ping", headers={"X-Admin-Pin": "1234"}).status_code == 401    # the PIN opens nothing itself
    assert r.device("127.0.0.1").post("/api/auth/setup", json={"password": PASSWORD}).status_code == 403
    assert c.post("/api/auth/setup", json={"password": PASSWORD, "pin": "9999"}).status_code == 403
    assert c.post("/api/auth/setup", json={"password": PASSWORD, "pin": "1234"}).status_code == 200 and inside(c)
    again = Room(path, pin="1234").device()                                                # the line is still in .env
    assert again.get("/api/auth").json()["setup"] == "" and login(again, "1234") == 403 and login(again) == 200


def test_cookie_is_hidden_from_scripts_and_separate_for_each_port(room):
    c = room.device()
    cookie = c.post("/api/auth/login", json={"password": PASSWORD}).headers["set-cookie"]
    assert "HttpOnly" in cookie and "samesite=strict" in cookie.lower() and cookie.startswith("classroom_session_8000=")
    assert room.device(port=8001).post("/api/auth/login", json={"password": PASSWORD}).headers["set-cookie"].startswith("classroom_session_8001=")


def test_sign_out_and_a_day_later(room):
    c, d = room.device(), room.device()
    assert login(c) == login(d) == 200
    token = c.cookies["classroom_session_8000"]
    c.post("/api/auth/logout")
    assert not inside(c) and inside(d)
    c.cookies.set("classroom_session_8000", token)
    assert not inside(c)                                   # a copied cookie is no use after signing out
    room.now += SESSION_SECONDS + 1
    assert not inside(d)


def test_wrong_tries_lock_only_that_computer(room):
    bad, good = room.device("10.0.0.6"), room.device("10.0.0.7")
    assert [login(bad, "nope") for _ in range(MAX_WRONG + 1)] == [403] * MAX_WRONG + [429]
    assert login(bad) == 429 and login(good) == 200
    assert good.post("/api/auth/login", json={"password": "nope"}).json()["detail"] == "Password not recognized."
    room.now += WRONG_WINDOW + 1
    assert login(bad) == 200


def test_changing_the_password_signs_out_everyone_else(room):
    c, d = room.device(), room.device()
    login(c); login(d)
    change = lambda current, new: c.post("/api/admin/password", json={"current": current, "password": new}).status_code
    assert change("wrong", NEW) == 403 and change(PASSWORD, "1234567890123") == 422 and inside(d)
    assert change(PASSWORD, NEW) == 200 and inside(c) and not inside(d)
    assert login(d) == 403 and login(d, NEW) == 200


def test_file_holds_no_password_and_a_damaged_one_locks_the_pages(room, path):
    c = room.device("127.0.0.1")
    login(c)
    assert PASSWORD not in path.read_text() and set(json.loads(path.read_text())) == {"salt", "rounds", "hash"}
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    for damage in ("", "{}", "[]", '{"salt": "zz"}'):
        path.write_text(damage)
        assert c.get("/api/admin/ping").status_code == 500
        r = c.post("/api/auth/setup", json={"password": NEW})
        assert r.status_code == 500 and "set_password.py" in r.json()["detail"]


@pytest.mark.parametrize("password, ok", [("short", False), ("1234567890", False), ("aaaaaaaaaaaa", False), ("x" * 201, False), ("maple river", True), ("café señor ñandú", True)])
def test_password_rules(password, ok):
    assert (problem_with(password) == "") is ok


def test_forgotten_password_tool_works_while_the_server_runs(room, path):
    c = room.device()
    login(c)
    code = ("import runpy, getpass; answers = iter(['12345', 'copper lantern 7', 'copper lantern 7']); getpass.getpass = lambda p: next(answers); "
            "runpy.run_path('tools/set_password.py', run_name='__main__')")
    subprocess.run([sys.executable, "-c", code], check=True, env={**os.environ, "CLASSROOM_DATA": str(path.parent)}, capture_output=True)
    assert not inside(c) and login(c) == 403 and login(c, NEW) == 200


def test_pages_name_their_scripts_by_version(room):
    html = room.device().get("/admin.html").text
    assert 'src="admin.js?v=' in html and 'href="admin.css?v=' in html
