"""The classroom network may have no internet, so the pages can't load anything from outside the app."""
import re

import pytest
from fastapi.testclient import TestClient

from classroom.app import STATIC, create_app

PAGES = sorted(p.name for p in STATIC.iterdir() if p.suffix in {".html", ".css", ".js"})


@pytest.mark.parametrize("name", PAGES)
def test_pages_load_nothing_from_the_internet(name):
    text = (STATIC / name).read_text(encoding="utf-8")
    assert not re.findall(r"""(?:url\(|@import|src=|href=|fetch\(|import\()\s*["'`]?(?:https?:)?//[^\s"'`)]+""", text)


def test_every_font_is_served():
    c = TestClient(create_app())
    assert '@import url("fonts.css")' in c.get("/theme.css").text
    files = set(re.findall(r'url\("(fonts/[^"]+)"\)', c.get("/fonts.css").text))
    assert files == {f"fonts/{p.name}" for p in (STATIC / "fonts").glob("*.woff2")}
    for f in files:
        r = c.get(f"/{f}")
        assert r.status_code == 200 and r.content[:4] == b"wOF2"
