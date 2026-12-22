import importlib.util
import json
import random
from datetime import datetime
from pathlib import Path

import pytest

from classroom.schedule import clean_schedules

spec = importlib.util.spec_from_file_location("practice", Path(__file__).resolve().parent.parent / "tools" / "practice.py")
practice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(practice)


def test_practice_day_starts_now_and_stays_before_midnight():
    day = practice.school_day(datetime(2026, 12, 22, 19, 30, 40), 12)
    assert clean_schedules([day])[0]["override_dates"] == ["2026-12-22"]
    assert day["periods"]["1"] == {"name": "Period 1", "start": "19:32", "end": "19:44"}
    assert day["periods"]["2"]["start"] == "19:46" and len(day["periods"]) == 8
    assert list(practice.school_day(datetime(2026, 12, 22, 23, 30), 12)["periods"]) == ["1", "2"]


def test_practice_folder_is_separate_and_fresh(tmp_path):
    folder = tmp_path / "practice"
    folder.mkdir(); (folder / "records.db").write_text("old")
    roster = practice.set_up(folder, datetime(2026, 12, 22, 19, 30), 12)
    assert not (folder / "records.db").exists()
    assert json.loads((folder / "roster.json").read_text()) == roster and len(roster) == 8
    with pytest.raises(SystemExit):
        practice.set_up(folder, datetime(2026, 12, 22, 23, 55), 12)


def test_practice_students_mostly_come_and_three_ask_for_the_pass():
    ids = [str(i) for i in range(28)]
    todo = practice.plan(ids, {"start": 1000, "end": 1000 + 720}, 2, random.Random(1))
    assert len({i for _, i in todo}) == 26 and len(todo) == 29 and todo == sorted(todo)
