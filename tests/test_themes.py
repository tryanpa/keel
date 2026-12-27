"""Every theme in Settings has its colors, and the words stay readable in them."""
import re

import pytest

from classroom.app import STATIC
from classroom.state import CHOICES, PassState
from conftest import teacher

THEMES = [t for t in CHOICES["theme"] if t != "standard"]
NEW = ["magenta", "synthwave"]


def tokens(name, selector):
    """The colors a stylesheet gives in its first block for this selector."""
    text = (STATIC / name).read_text(encoding="utf-8")
    block = re.search(r"(?m)^" + re.escape(selector) + r"\{(.*?)\}", text, re.S).group(1)
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-f]{3,6})\b", block))


def contrast(a, b):
    def light(c):
        c = c[1:] if len(c) == 7 else "".join(x * 2 for x in c[1:])
        rgb = [int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        return sum(w * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4) for w, v in zip((.2126, .7152, .0722), rgb))
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + .05) / (lo + .05)


@pytest.mark.parametrize("theme", CHOICES["theme"])
def test_theme_can_be_chosen(theme):
    c = teacher(PassState({}))
    assert c.put("/api/admin/settings", json={"theme": theme}).status_code == 200
    assert c.get("/api/state").json()["settings"]["theme"] == theme
    assert f'["{theme}", ' in (STATIC / "admin.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("theme", THEMES)
def test_theme_sets_every_color(theme):
    assert set(tokens("theme.css", ":root")) <= set(tokens("theme.css", f"[data-theme={theme}]"))


@pytest.mark.parametrize("theme", NEW)
def test_words_are_readable(theme):
    t = tokens("theme.css", f"[data-theme={theme}]")
    pairs = [(ink, back) for ink in ("text", "ink2", "label", "muted", "green", "blue", "amber", "over", "red-ink", "amber-ink") for back in ("bg", "panel", "panel2")]
    pairs += [("on-green", "green"), ("green", "green-bg"), ("green", "choice"), ("blue", "blue-bg"), ("amber", "amber-bg"), ("red-ink", "red-bg"), ("over", "red-bg")]
    board = t | tokens("classboard.css", f".tech[data-theme={theme}]")
    low = [(a, b, round(contrast(t[a], t[b]), 1)) for a, b in pairs if contrast(t[a], t[b]) < 4.5]
    low += [("board", a, b) for a, b in [("text", "panel2"), ("ink2", "panel2"), ("green", "panel"), ("ink", "green"), ("ink", "red"), ("pale", "deep"), ("text", "deep")] if contrast(board[a], board[b]) < 4.5]
    assert not low
