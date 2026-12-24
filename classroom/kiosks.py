"""Paired kiosks: the devices allowed to show student names when students tap their name for the pass.

A teacher makes a code in Settings and enters it on the kiosk. The kiosk then keeps a long random key in a cookie; only a hash
of that key is saved, in <data>/kiosks.json.
"""
import hashlib
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional

CODE_DIGITS = 6
CODE_SECONDS = 5 * 60     # how long a code works
MAX_WRONG = 20            # wrong tries, from all devices together, before a code is thrown away


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()     # the key is random, so a slow hash adds nothing


class Kiosks:
    def __init__(self, path: Optional[Path] = None, clock: Callable[[], float] = time.time):
        self.path, self.clock = path, clock
        self._lock = threading.Lock()
        self._code: Optional[dict] = None       # {"code", "expires_at", "wrong"}: one at a time, never saved
        self._paired: List[dict] = self._load()

    def _load(self) -> List[dict]:
        """A missing or damaged file means no kiosk is paired, so names stay hidden."""
        try:
            return [{"id": int(k["id"]), "hash": str(k["hash"]), "address": str(k["address"]), "paired_at": float(k["paired_at"])}
                    for k in json.loads(self.path.read_text(encoding="utf-8"))] if self.path else []
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def _save(self, paired: List[dict]) -> None:
        """Written first, then used: a list that can't be saved is not in effect either."""
        if self.path:
            tmp = self.path.with_name(f"{self.path.name}.{secrets.token_hex(4)}.tmp")
            with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
                json.dump(paired, f, indent=1)
            os.replace(tmp, self.path)
        self._paired = paired

    # -- codes
    def new_code(self) -> dict:
        """A fresh code. It replaces any earlier one."""
        with self._lock:
            self._code = {"code": f"{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}", "expires_at": self.clock() + CODE_SECONDS, "wrong": 0}
        return self.code()

    def code(self) -> Optional[dict]:
        """The code that works right now, if any."""
        c = self._code
        return {"code": c["code"], "expires_at": c["expires_at"]} if c and self.clock() < c["expires_at"] else None

    def pair(self, code: str, address: str) -> Optional[str]:
        """Use up the code. Returns the key the kiosk keeps, or None when the code is wrong, used or expired."""
        with self._lock:
            now = self.code()
            if now is None:
                return None
            if not secrets.compare_digest(code.encode("utf-8", "surrogatepass"), now["code"].encode()):
                self._code["wrong"] += 1
                if self._code["wrong"] >= MAX_WRONG:
                    self._code = None
                return None
            token = secrets.token_urlsafe(32)
            number = max((k["id"] for k in self._paired), default=0) + 1
            self._save(self._paired + [{"id": number, "hash": _hash(token), "address": address, "paired_at": self.clock()}])
            self._code = None
            return token

    # -- paired devices
    def find(self, token: Optional[str]) -> Optional[int]:
        """The number of the kiosk that holds this key, or None if it isn't paired (any more)."""
        if not token:
            return None
        mine = _hash(token)
        return next((k["id"] for k in self._paired if secrets.compare_digest(k["hash"], mine)), None)

    def list(self) -> List[dict]:
        return [{k: v for k, v in one.items() if k != "hash"} for one in self._paired]

    def unpair(self, number: int) -> bool:
        with self._lock:
            rest = [k for k in self._paired if k["id"] != number]
            if len(rest) == len(self._paired):
                return False
            self._save(rest)
            return True
