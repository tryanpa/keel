import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import import_catsv3  # noqa: E402
from classroom.attendance import Attendance  # noqa: E402
from classroom.db import open_records  # noqa: E402


def test_import_everything_twice(tmp_path):
    src, out = tmp_path / "cats" / "data", tmp_path / "data"
    (src / "schedules").mkdir(parents=True); (src / "scans").mkdir()
    (src / "students.csv").write_text("id,first_name,last_name,period\n1001,Ava,Johnson,1\n1001,Ava,Johnson,2\n1002,Ben,Carter,1\n")
    period = lambda a, b: {"name": "x", "start": a, "end": b}
    (src / "schedules/standard.json").write_text(json.dumps(
        {"days_of_week": ["Monday"], "override_dates": ["2026-05-05"], "passing_minutes": 5, "periods": {"1": period("08:20", "09:10"), "2": period("09:15", "10:05")}}))
    (src / "schedules/nwea.json").write_text(json.dumps(
        {"days_of_week": [], "override_dates": ["2026-05-05"], "passing_minutes": 5, "periods": {"1": period("10:00", "11:00")}}))
    (src / "schedules/._junk.json").write_text("junk")
    (src / "scans/2026-05-04.json").write_text(json.dumps({"1001_1": {"time": "08:30"}, "777_1": {"time": "08:20"}}))
    (src / "scans/2026-05-05.json").write_text(json.dumps({"1002_1": {"time": "10:01"}, "1001_2": {"time": "15:00"}}))
    (src / "detention.json").write_text(json.dumps({"1002": [{"date": "2026-05-04", "reason": "tardies", "served": True, "served_date": "2026-05-06"}]}))
    before = {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}

    for _ in range(2):
        notes = import_catsv3.main(tmp_path / "cats", out)
    assert any("Nwea and Standard both claimed 2026-05-05" in n for n in notes) and any("1 old scans" in n for n in notes)
    assert {p: p.read_bytes() for p in src.rglob("*") if p.is_file()} == before      # the old folder is untouched
    assert list(json.loads((out / "roster.json").read_text())) == ["1", "2"]

    att = Attendance(open_records(out), None, lambda: {}, lambda: {}, lambda: 1.9e9)
    got = {(r["day"][-2:], r["period"], r["name"]): r["status"] for r in att.records()}
    assert got == {("04", "1", "Ava Johnson"): "tardy", ("04", "1", "Ben Carter"): "absent", ("04", "1", "Former student 777"): "on-time",
                   ("05", "1", "Ava Johnson"): "absent", ("05", "1", "Ben Carter"): "on-time", ("05", "2", "Ava Johnson"): "on-time"}
    assert [d["served_day"] for d in att.detentions()] == ["2026-05-06"]
