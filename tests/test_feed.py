"""Posts from the teacher's website. No test here uses the internet."""

import pytest

from classroom.feed import CHECK_SECONDS, RETRY_SECONDS, UNREACHABLE, Feed, FeedError, clean_address, parse, read_site
from classroom.state import PassState
from conftest import teacher

ATOM = b"""<?xml version='1.0' encoding='UTF-8'?><feed xmlns='http://www.w3.org/2005/Atom'><title type='text'>Photo Class</title>
<entry><title>Warmup 80</title><content type='html'>&lt;p&gt;Identify this &lt;b&gt;lens&lt;/b&gt;&lt;/p&gt;&lt;script&gt;alert(1)&lt;/script&gt;&lt;div&gt;Fish &amp;amp; chips&lt;/div&gt;</content></entry>
<entry><title/><content type='html'>No title here</content></entry></feed>"""
RSS = b"""<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Room 12</title>
<item><title>Quiz &amp;amp; review</title><description>Short</description><content:encoded><![CDATA[<p>The whole post</p>]]></content:encoded></item></channel></rss>"""
PAGE = b"""<html><head><link rel="stylesheet" href="x.css"><link rel="alternate" type="application/atom+xml" href="/feeds/posts"></head></html>"""


class Web:
    """A pretend internet: addresses and what they answer."""
    def __init__(self):
        self.pages, self.asked, self.now = {"https://www.example.com": PAGE, "https://www.example.com/feeds/posts": ATOM}, [], 1000.0

    def get(self, url):
        self.asked.append(url)
        if url not in self.pages:
            raise FeedError(UNREACHABLE)
        return url, self.pages[url]


def test_reads_atom_and_rss_as_plain_text():
    a = parse(ATOM)
    assert a["title"] == "Photo Class"
    assert a["posts"] == [{"title": "Warmup 80", "text": "Identify this lens Fish & chips"}, {"title": "No title here", "text": ""}]
    assert parse(RSS) == {"title": "Room 12", "posts": [{"title": "Quiz & review", "text": "The whole post"}]}


@pytest.mark.parametrize("body", [b"", b"hello", PAGE, b"<svg/>", b'<!DOCTYPE x [<!ENTITY a "b">]><rss><channel/></rss>'])
def test_other_files_are_not_feeds(body):
    assert parse(body) is None


def test_finds_the_feed_from_the_sites_address():
    web = Web()
    assert read_site("https://www.example.com", web.get)["feed"] == "https://www.example.com/feeds/posts"
    web.pages["https://www.example.com"] = b"<html>nothing</html>"
    with pytest.raises(FeedError, match="No feed"):
        read_site("https://www.example.com", web.get)
    web.pages["https://www.example.com"] = PAGE.replace(b"/feeds/posts", b"file:///etc/passwd")
    with pytest.raises(FeedError, match="No feed"):
        read_site("https://www.example.com", web.get)


def test_addresses():
    assert clean_address(" www.example.com ") == "https://www.example.com"
    assert clean_address("http://example.com/feed") == "http://example.com/feed"
    for bad in ("", "example", "file:///etc/passwd", "ftp://example.com", "https://a b.com", "https://me:pw@example.com"):
        with pytest.raises(FeedError):
            clean_address(bad)


def test_keeps_the_last_posts_when_the_site_is_down(tmp_path):
    web = Web()
    f = Feed(tmp_path / "feed.json", clock=lambda: web.now, get=web.get)
    assert not f.due() and f.showing() == []
    f.set(True, "www.example.com", 1)
    assert f.due() and f.check() and not f.due()
    assert f.showing() == [{"title": "Warmup 80", "text": "Identify this lens Fish & chips", "from": "Photo Class"}]
    web.now += CHECK_SECONDS
    assert f.due() and not f.check()          # nothing new
    assert web.asked[-1].endswith("/feeds/posts")
    web.pages.clear()
    web.now += CHECK_SECONDS
    f.check()
    assert f.data["error"] == UNREACHABLE and len(f.showing()) == 1
    web.now += RETRY_SECONDS
    assert f.due()
    again = Feed(tmp_path / "feed.json", clock=lambda: web.now, get=web.get)       # after a restart
    assert again.showing() == f.showing()
    f.set(True, "other.example.com", 1)
    assert f.showing() == []                   # another site's posts are gone
    f.set(False, "other.example.com", 1)
    assert not f.due()


def test_teacher_turns_it_on_and_the_classboard_gets_the_posts():
    web = Web()
    c = teacher(PassState({}), feed=Feed(clock=lambda: web.now, get=web.get))
    assert c.get("/api/admin/feed").json()["on"] is False and web.asked == []
    before = c.get("/api/state").json()["classboard_version"]
    r = c.put("/api/admin/feed", json={"on": True, "address": "www.example.com", "count": 2})
    assert r.status_code == 200 and r.json()["title"] == "Photo Class" and r.json()["error"] == ""
    assert c.get("/api/state").json()["classboard_version"] > before
    assert [p["from"] for p in c.get("/api/classboard").json()["posts"]] == ["Photo Class", "Photo Class"]
    assert c.put("/api/admin/feed", json={"on": True, "address": "nope", "count": 2}).status_code == 422
    assert c.put("/api/admin/feed", json={"on": True, "address": "www.example.com", "count": 9}).status_code == 422
    c.put("/api/admin/feed", json={"on": False, "address": "www.example.com", "count": 2})
    assert c.get("/api/classboard").json()["posts"] == []
    c.cookies.clear()
    assert c.get("/api/admin/feed").status_code == 401
    assert c.put("/api/admin/feed", json={"on": True, "address": "www.example.com"}).status_code == 401
