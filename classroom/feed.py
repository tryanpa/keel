"""Posts from the teacher's website, for the Classboard. Off until the teacher turns it on, because it needs the internet.

Most class sites publish a feed: a public file listing their newest posts (RSS or Atom). This reads it now and then and keeps
the last posts in feed.json, so the Classboard still has them when the internet or the site is down.
"""
import json
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, List, Optional, Tuple
from urllib.parse import urljoin, urlsplit

MOST_POSTS, TITLE_LENGTH, TEXT_LENGTH = 5, 80, 200
CHECK_SECONDS, RETRY_SECONDS = 15 * 60, 5 * 60
TIMEOUT, MAX_BYTES = 10, 3_000_000
FEED_TYPES = ("application/rss+xml", "application/atom+xml")
UNREACHABLE = "The website could not be reached. This option requires internet access on the computer that runs the server."
NO_FEED = "No feed was found at that address. Try the address of the feed itself, if the website lists one."


class FeedError(Exception):
    """Something to tell the teacher."""


def clean_address(text: str) -> str:
    """A web address as a teacher would type it: strobsy.com and https://strobsy.com/ both work."""
    s = (text or "").strip()
    if s and "://" not in s:
        s = "https://" + s
    try:
        parts = urlsplit(s)
        ok = parts.scheme in ("http", "https") and parts.hostname and "." in parts.hostname and not parts.username and parts.port != 0
    except ValueError:
        ok = False
    if not ok or len(s) > 500 or any(c.isspace() for c in s):
        raise FeedError("Enter a website address, such as www.example.com")
    return s


def download(url: str) -> Tuple[str, bytes]:
    """The page at this address, and the address it ended up at."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; feed reader)", "Accept": "application/rss+xml, application/atom+xml, application/xml, text/html"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            body = r.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise FeedError("The website's feed is too large to read.")
            return r.geturl(), body
    except urllib.error.HTTPError as e:
        raise FeedError(f"The website answered with an error ({e.code}).")
    except (OSError, ValueError):         # no internet, no such site, too slow, a bad certificate
        raise FeedError(UNREACHABLE)


class _Text(HTMLParser):
    """The words of a post, without its markup."""
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "style")
        self.parts.append(" " if tag in ("p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4") else "")

    def handle_endtag(self, tag):
        self.skip = max(0, self.skip - (tag in ("script", "style")))

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def plain(markup: str, most: int) -> str:
    p = _Text()
    p.feed(markup or "")
    p.close()
    s = " ".join("".join(p.parts).split())
    return s if len(s) <= most else s[:most - 1].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and "alternate" in (a.get("rel") or "").lower().split() and (a.get("type") or "").lower() in FEED_TYPES and a.get("href"):
            self.found.append(a["href"])


def parse(body: bytes) -> Optional[dict]:
    """{"title", "posts"} from an RSS or Atom file, newest first as the site lists them, or None if it isn't one."""
    if b"<!ENTITY" in body:
        return None
    try:
        top = ET.fromstring(body.strip())
    except (ET.ParseError, ValueError, LookupError):
        return None
    name = lambda e: e.tag.rsplit("}", 1)[-1].lower() if isinstance(e.tag, str) else ""
    if name(top) not in ("rss", "feed", "rdf"):
        return None

    def first(e, *names) -> str:
        for n in names:
            for kid in e:
                if name(kid) == n and "".join(kid.itertext()).strip():
                    return "".join(kid.itertext())
        return ""

    channel = next((e for e in top if name(e) == "channel"), top)
    posts = []
    for item in (e for e in top.iter() if name(e) in ("item", "entry")):
        title = plain(first(item, "title"), TITLE_LENGTH)
        text = plain(first(item, "encoded", "content", "description", "summary"), TEXT_LENGTH)
        if title or text:
            posts.append({"title": title, "text": text} if title else {"title": plain(text, TITLE_LENGTH), "text": ""})
        if len(posts) == MOST_POSTS:
            break
    return {"title": plain(first(channel, "title"), 40), "posts": posts}


def read_site(address: str, get: Callable[[str], Tuple[str, bytes]] = download) -> dict:
    """Read a feed, or a web page that says where its feed is. Returns {"title", "posts", "feed"}."""
    where, body = get(address)
    got = parse(body)
    if got is None:
        links = _Links()
        links.feed(body.decode("utf-8", "replace"))
        if not links.found:
            raise FeedError(NO_FEED)
        where = urljoin(where, links.found[0])
        if urlsplit(where).scheme not in ("http", "https"):
            raise FeedError(NO_FEED)
        got = parse(get(where)[1])
        if got is None:
            raise FeedError(NO_FEED)
    return {**got, "feed": where}


class Feed:
    def __init__(self, path: Optional[Path] = None, clock: Callable[[], float] = time.time, get: Callable[[str], Tuple[str, bytes]] = download):
        self.path, self.clock, self.get, self.version = path, clock, get, 0
        self.lock = threading.Lock()
        self.data = {"on": False, "address": "", "feed": "", "count": 3, "title": "", "posts": [], "checked": None, "tried": None, "error": ""}
        if path and path.exists():
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                self.data.update({k: v for k, v in saved.items() if k in self.data})
            except (OSError, ValueError, AttributeError):       # only a copy of what is on the website
                pass

    def _save(self) -> None:
        if self.path:
            tmp = self.path.with_suffix(".tmp")          # never leave a half-written file behind
            tmp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
            tmp.replace(self.path)

    def set(self, on: bool, address: str, count: int) -> None:
        address = clean_address(address) if address.strip() or on else ""
        if not 1 <= count <= MOST_POSTS:
            raise FeedError(f"Choose 1 to {MOST_POSTS} posts")
        with self.lock:
            if address != self.data["address"]:           # another site: forget the old one's posts
                self.data.update(address=address, feed="", title="", posts=[], checked=None, tried=None, error="")
            self.data.update(on=on, count=count)
            self.version += 1
            self._save()

    def due(self) -> bool:
        d = self.data
        return bool(d["on"] and d["address"]) and (d["tried"] is None or not 0 <= self.clock() - d["tried"] < (RETRY_SECONDS if d["error"] else CHECK_SECONDS))

    def check(self) -> bool:
        """Read the website now. Slow, so not on the server's main thread. True if what the Classboard shows changed."""
        address, feed = self.data["address"], self.data["feed"]
        if not address:
            return False
        try:
            got, error = read_site(feed or address, self.get), ""
        except FeedError as e:
            got, error = None, str(e)
        with self.lock:
            if self.data["address"] != address:            # changed while this was reading the old one
                return False
            now, before = self.clock(), (self.data["title"], self.data["posts"])
            self.data.update(tried=now, error=error)
            if got:
                self.data.update(got, checked=now)
            changed = (self.data["title"], self.data["posts"]) != before
            self.version += changed
            self._save()
            return changed

    def showing(self) -> List[dict]:
        d = self.data
        return [{**p, "from": d["title"] or urlsplit(d["address"]).hostname} for p in d["posts"][:d["count"]]] if d["on"] else []
