"""Resource checkout: adding resources, scanning an item and then an ID, the tap choices, due times and the log."""
from datetime import datetime

import pytest

from test_attendance import room  # noqa: F401  (a fixture)


@pytest.fixture
def shop(room):  # noqa: F811
    c = room
    c.clock.at("2026-09-14", "08:18")
    c.put("/api/admin/settings", json={"checkout": "on", "pass_block_first": "0", "pass_block_last": "0"})
    c.make = lambda name="Calculator", kind="numbered", **more: c.post("/api/admin/resources", json={"name": name, "kind": kind, "count": 3, **more})
    c.kiosk = lambda **body: c.post("/api/scan", json=body).json()
    c.borrow = lambda item, sid, **more: c.kiosk(id=sid, item=item, **more)
    c.list = lambda: {r["name"]: r for r in c.get("/api/admin/resources").json()["resources"]}
    c.outs = lambda: [(r["item"], r["name"]) for r in c.get("/api/admin/checkouts/out").json()["rows"]]
    return c


def first(c, n=0, period="1"):
    s = c.get("/api/admin/roster").json()["roster"][period][n]
    return s["id"], s["name"]


# ------------------------------------------------------------------ scanning
def test_scan_the_item_then_the_id_then_the_item_again(shop):
    c = shop
    sid, name = first(c)
    assert c.make().status_code == 200
    r = c.scan("CALC-01")
    assert r["result"] == "item" and r["item"] == "Calculator 01" and "end of class" in r["message"]
    r = c.borrow("CALC-01", sid)
    assert r["result"] == "borrowed" and r["student"] == name and "9:10 AM" in r["message"]
    assert c.outs() == [("Calculator 01", name)]
    c.clock.t += 60
    r = c.scan("calc-01")                                   # whatever case the scanner sends
    assert r["result"] == "item_returned" and name in r["message"] and c.outs() == []


def test_the_item_read_twice_is_not_a_return(shop):
    c = shop
    sid, _ = first(c)
    c.make(); c.borrow("CALC-01", sid)
    c.clock.t += 3
    assert c.scan("CALC-01")["result"] == "still_out" and len(c.outs()) == 1


def test_borrowing_checks_in_once_and_leaves_the_pass_alone(shop):
    c = shop
    sid, name = first(c)
    c.make(); c.make("Ruler", "counted")
    r = c.borrow("CALC-01", sid)
    assert r["check_in"]["status"] == "on-time" and "checked in" in r["message"]
    assert "check_in" not in c.borrow("RULE", sid)
    state = c.get("/api/state").json()
    assert state["out"] is None and state["queue"] == []


def test_counted_resources_use_the_id_both_ways(shop):
    c = shop
    (a, _), (b, _) = first(c), first(c, 1)
    c.make("Ruler", "counted", count=1)
    assert c.scan("RULE")["counted"] is True
    assert c.borrow("RULE", a)["result"] == "borrowed"
    assert c.scan("RULE")["result"] == "item"               # can't tell whose without the ID
    assert c.borrow("RULE", b)["result"] == "all_out"
    assert c.borrow("RULE", a)["result"] == "item_returned"
    assert c.borrow("RULE", b)["result"] == "borrowed"


def test_limit_taken_and_unknown(shop):
    c = shop
    (a, _), (b, _) = first(c), first(c, 1)
    c.make(); c.put("/api/admin/settings", json={"checkout_limit": "1"})
    c.borrow("CALC-01", a)
    assert c.borrow("CALC-02", a)["result"] == "limit"
    assert c.borrow("CALC-01", b)["result"] == "taken"
    assert c.borrow("NOPE-01", b)["result"] == "item_unknown"
    assert c.borrow("CALC-02", "999999")["result"] == "not_found"
    assert len(c.outs()) == 1


def test_guessing_ids_through_an_item_is_limited_too(shop):
    c = shop
    c.make()
    for n in range(20):
        c.borrow("CALC-01", f"77{n:04d}")
    assert c.borrow("CALC-01", first(c)[0])["result"] == "rate_limited"


def test_works_while_passes_are_suspended_and_not_while_off(shop):
    c = shop
    sid, _ = first(c)
    c.make(); c.put("/api/admin/settings", json={"passes_suspended": "on"})
    assert c.borrow("CALC-01", sid)["result"] == "borrowed"
    c.put("/api/admin/settings", json={"checkout": "off"})
    assert c.scan("CALC-01")["result"] == "not_found"
    assert c.get("/api/state").json()["checkout"] is None


def test_nothing_with_a_name_or_id_reaches_every_screen(shop):
    c = shop
    sid, name = first(c)
    c.make(); r = c.borrow("CALC-01", sid)
    assert sid not in str(r)
    c.clock.t += 60
    text = c.get("/api/state").text
    assert name not in text and sid not in text


# ------------------------------------------------------------------ tapping
def test_tap_is_off_by_default_and_asks_when_on(shop):
    c = shop
    sid, name = first(c)
    c.make(); c.make("Ruler", "counted")
    c.scan(sid); c.clock.t += 60
    c.put("/api/admin/settings", json={"checkout_tap": "on"})
    r = c.scan(sid)
    assert r["result"] == "choose" and r["pass"]["blocked"] is None and [x["name"] for x in r["resources"]] == ["Calculator", "Ruler"]
    assert sid not in str(r) and c.get("/api/state").json()["out"] is None      # nothing has happened yet
    assert c.borrow("CALC-02", sid, action="borrow")["result"] == "borrowed"
    r = c.scan(sid)
    assert [h["code"] for h in r["held"]] == ["CALC-02"]
    assert next(x for x in r["resources"] if x["name"] == "Calculator")["here"] == 2
    assert c.borrow("CALC-02", sid, action="return")["result"] == "item_returned"
    assert c.borrow("CALC-02", sid, action="return")["result"] == "not_yours"
    assert c.kiosk(id=sid, action="pass")["result"] == "started"
    assert c.scan(sid)["result"] == "returned"              # coming back never asks


def test_tap_a_second_counted_one_is_not_a_return(shop):
    c = shop
    sid, _ = first(c)
    c.make("Ruler", "counted")
    assert c.borrow("RULE", sid, action="borrow")["result"] == "borrowed"
    assert c.borrow("RULE", sid, action="borrow")["result"] == "still_out"
    assert len(c.outs()) == 1


def test_tap_lets_the_student_whose_turn_it_is_start(shop):
    c = shop
    (a, _), (b, _) = first(c), first(c, 1)
    c.make(); c.scan(a); c.scan(b); c.clock.t += 60
    c.scan(a)                                               # a takes the pass, b waits
    c.put("/api/admin/settings", json={"checkout_tap": "on"})
    assert c.kiosk(id=b, action="pass")["result"] == "queued"
    assert c.scan(b)["pass"]["waiting"] is True
    assert c.scan(a)["result"] == "returned"
    assert c.scan(b)["result"] == "started"


def test_first_scan_still_checks_in_with_tap_on(shop):
    c = shop
    sid, _ = first(c)
    c.make(); c.put("/api/admin/settings", json={"checkout_tap": "on"})
    assert c.scan(sid)["result"] == "checked_in" and c.scan(sid)["result"] == "already_in"


def test_tap_with_no_resources_goes_straight_to_the_pass(shop):
    c = shop
    sid, _ = first(c)
    c.put("/api/admin/settings", json={"checkout_tap": "on"})
    c.scan(sid); c.clock.t += 60
    assert c.scan(sid)["result"] == "started"


# ------------------------------------------------------------------ due back
def test_due_times_and_late(shop):
    c = shop
    sid, _ = first(c)
    c.make(); c.make("Headphones", due="day"); c.make("Novel", due="2")
    c.put("/api/admin/settings", json={"checkout_limit": "5"})
    for item in ("CALC-01", "HEAD-01", "NOVE-01"):
        c.borrow(item, sid)
    due = {r["item"]: datetime.fromtimestamp(r["due_at"]) for r in c.get("/api/admin/checkouts/out").json()["rows"]}
    ends = [x["end"] for x in c.day()["classes"]]
    assert due["Calculator 01"].strftime("%H:%M") == "09:10"
    assert due["Headphones 01"] == datetime.fromtimestamp(max(ends))
    assert due["Novel 01"] == datetime(2026, 9, 17)         # the end of Wednesday
    c.clock.t = due["Calculator 01"].timestamp() + 60
    late = {r["item"]: r["late"] for r in c.get("/api/admin/checkouts/out").json()["rows"]}
    assert late == {"Calculator 01": True, "Headphones 01": False, "Novel 01": False}
    c.scan("CALC-01")
    assert next(r for r in c.get("/api/admin/checkouts").json()["rows"] if r["item"] == "Calculator 01")["late"] is True


# ------------------------------------------------------------------ the teacher's side
def test_ids_are_made_and_continue(shop):
    c = shop
    rid = c.make().json()["id"]
    assert [i["code"] for i in c.list()["Calculator"]["items"]] == ["CALC-01", "CALC-02", "CALC-03"]
    c.make("Calculus book", count=1); assert c.list()["Calculus book"]["items"][0]["code"] == "CALC2-01"
    assert c.post(f"/api/admin/resources/{rid}/items", json={"count": 2}).status_code == 200
    assert c.list()["Calculator"]["items"][-1]["code"] == "CALC-05"


def test_own_barcodes_must_be_new_and_not_a_student(shop):
    c = shop
    sid, _ = first(c)
    assert c.make("Textbook", "own", codes=["TX1001", "TX1002"]).status_code == 200
    for codes in (["TX1001"], [sid], ["TX2", "TX2"], ["AB1", "AB1"], []):
        assert c.make("Atlas", "own", codes=codes).status_code == 422
    assert "Atlas" not in c.list()                          # all or nothing
    assert c.scan("TX1002")["item"] == "Textbook TX1002"


def test_a_list_is_all_or_nothing(shop):
    c = shop
    add = lambda text: c.post("/api/admin/resources/list", json={"text": text})
    assert "Line 2" in add("Marker, 5\nGlue, lots").json()["detail"] and c.list() == {}
    assert add("Name\tHow many\nMarker\t5\nNovel set\t2\t14").json()["added"] == 2
    assert c.list()["Novel set"]["due"] == "14" and c.list()["Marker"]["due"] == "class"


def test_remove_lost_and_mark_returned(shop):
    c = shop
    sid, name = first(c)
    rid = c.make().json()["id"]
    c.borrow("CALC-01", sid)
    item = c.list()["Calculator"]["items"][0]
    assert item["last"]["name"] == name
    assert c.delete(f"/api/admin/resources/{rid}").status_code == 422
    assert c.delete(f"/api/admin/resources/items/{item['id']}").status_code == 422
    c.post(f"/api/admin/resources/items/{item['id']}/lost", json={"lost": True})
    assert c.outs() == [] and c.list()["Calculator"]["total"] == 2
    assert c.get("/api/admin/checkouts").json()["rows"][0]["status"] == "lost"
    assert c.scan("CALC-01")["result"] == "item" and c.list()["Calculator"]["total"] == 3      # found
    c.borrow("CALC-02", sid)
    ids = [r["id"] for r in c.get("/api/admin/checkouts/out").json()["rows"]]
    assert c.post("/api/admin/checkouts/return", json={"ids": ids}).json()["returned"] == 1
    assert c.delete(f"/api/admin/resources/{rid}").status_code == 200
    assert c.get("/api/admin/checkouts?q=Calculator").json()["total"] == 2                     # the log stays


def test_csv_and_password(shop):
    c = shop
    sid, _ = first(c)
    c.make('=HYPERLINK("x")'); c.borrow(c.list()['=HYPERLINK("x")']["items"][0]["code"], sid)
    assert "\n=HYPERLINK" not in c.get("/api/admin/checkouts.csv").text and sid in c.get("/api/admin/checkouts.csv").text
    c.post("/api/auth/logout")
    for path in ("resources", "checkouts", "checkouts/out", "checkouts.csv", "checkout/kiosks"):
        assert c.get("/api/admin/" + path).status_code == 401
    assert c.get("/labels.html").status_code == 200         # holds nothing by itself


def test_settings_know_whether_a_kiosk_can_be_touched(shop):
    c = shop
    with c.websocket_connect("/ws?role=kiosk&touch=1"):
        assert c.get("/api/admin/checkout/kiosks").json() == {"open": 1, "touch": 1}
    assert c.get("/api/admin/checkout/kiosks").json()["open"] == 0
