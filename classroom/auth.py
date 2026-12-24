"""The admin password. One password for the room, kept only as a salted hash in <data>/password.json.

Forgot it? Run tools/set_password.py on the computer that runs the server.
"""
import hashlib
import json
import os
import secrets
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable, Dict, List, Optional

MIN_LENGTH, MAX_LENGTH = 10, 200
ROUNDS = 600_000               # PBKDF2-SHA256: slow on purpose, and in every Python (scrypt is missing from some Macs)
SESSION_SECONDS = 12 * 3600    # signed in for a school day
MAX_WRONG, WRONG_WINDOW = 10, 300    # wrong tries from one address before it has to wait, and for how long


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def is_this_computer(address: str) -> bool:
    return address in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def problem_with(password: str) -> str:
    """Why this can't be the password, or an empty string when it can."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters. A few unrelated words work well."
    if len(password) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters."
    if password.isdigit():
        return "Use more than just numbers."
    if len(set(password.lower())) < 4:
        return "That is too easy to guess. A few unrelated words work well."
    return ""


def _hash(password: str, salt: bytes, rounds: int) -> str:
    text = unicodedata.normalize("NFKC", password)
    return hashlib.pbkdf2_hmac("sha256", text.encode("utf-8", "surrogatepass"), salt, rounds).hex()


class Auth:
    def __init__(self, path: Optional[Path] = None, pin: str = "", rounds: int = ROUNDS, clock: Callable[[], float] = time.time):
        self.path, self.pin, self.rounds, self.clock = path, pin, rounds, clock
        self._memory: Optional[dict] = None                # used when there is no path
        self._sessions: Dict[str, tuple] = {}              # token -> (expires, salt of the password it was opened with)
        self._wrong: Dict[str, List[float]] = {}           # address -> times of wrong tries
        self._lock = threading.Lock()                      # one slow hash at a time, so guessing can't tie up a small computer

    # -- the stored password
    def _record(self) -> Optional[dict]:
        """Read each time, so tools/set_password.py works while the server runs. A damaged file locks the pages, never opens them."""
        if self.path is None:
            return self._memory
        try:
            r = json.loads(self.path.read_text(encoding="utf-8"))
            return {"salt": bytes.fromhex(r["salt"]).hex(), "rounds": int(r["rounds"]), "hash": str(r["hash"])}
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            raise AuthError(500, "The password file can't be read. Run tools/set_password.py on the computer that runs the server.")

    @property
    def is_set(self) -> bool:
        return self._record() is not None

    def set_password(self, password: str) -> None:
        """Save a new password. Everyone signed in with the old one is signed out."""
        why = problem_with(password)
        if why:
            raise AuthError(422, why)
        salt = secrets.token_bytes(16)
        record = {"salt": salt.hex(), "rounds": self.rounds, "hash": _hash(password, salt, self.rounds)}
        if self.path is None:
            self._memory = record
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"{self.path.name}.{secrets.token_hex(4)}.tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(record, f)
        os.replace(tmp, self.path)

    # -- wrong tries
    def _check(self, address: str, right: Callable[[], bool], message: str) -> None:
        """Run a check, counting wrong tries from this address. Call with the lock held."""
        now = self.clock()
        self._wrong = {a: keep for a, ts in self._wrong.items() if (keep := [t for t in ts if now - t < WRONG_WINDOW])}
        if len(self._wrong.get(address, [])) >= MAX_WRONG:
            raise AuthError(429, "Too many wrong tries. Wait five minutes and try again.")
        if not right():
            self._wrong.setdefault(address, []).append(now)
            raise AuthError(403, message)
        self._wrong.pop(address, None)

    def _matches(self, password: str) -> bool:
        r = self._record()
        return bool(r) and len(password) <= MAX_LENGTH and secrets.compare_digest(
            _hash(password, bytes.fromhex(r["salt"]), r["rounds"]).encode(), r["hash"].encode())

    # -- signing in
    def _open(self) -> str:
        now, token = self.clock(), secrets.token_urlsafe(32)
        self._sessions = {t: s for t, s in self._sessions.items() if s[0] > now}
        self._sessions[token] = (now + SESSION_SECONDS, self._record()["salt"])
        return token

    def signed_in(self, token: Optional[str]) -> bool:
        session, record = self._sessions.get(token or ""), self._record()
        return bool(session and record) and session[0] > self.clock() and session[1] == record["salt"]

    def login(self, password: str, address: str) -> str:
        with self._lock:
            if not self.is_set:
                raise AuthError(409, "No password has been created yet. Reload this page.")
            self._check(address, lambda: self._matches(password), "Password not recognized.")
            return self._open()

    def logout(self, token: Optional[str]) -> None:
        self._sessions.pop(token or "", None)

    def change(self, current: str, new: str, address: str) -> str:
        with self._lock:
            self._check(address, lambda: self._matches(current), "Current password not recognized.")
            self.set_password(new)
            return self._open()

    # -- the first password
    def setup_step(self, address: str) -> str:
        """What the first visitor must do: "" (nothing, there is a password), "pin" (prove they know the old PIN),
        "here" (this is the server's own screen) or "elsewhere" (not allowed: anyone on the network could claim it)."""
        if self.is_set:
            return ""
        if self.pin:
            return "pin"
        return "here" if is_this_computer(address) else "elsewhere"

    def setup(self, password: str, pin: str, address: str) -> str:
        with self._lock:
            step = self.setup_step(address)
            if step == "":
                raise AuthError(409, "A password already exists. Reload this page and sign in.")
            if step == "elsewhere":
                raise AuthError(403, "Create the password on the computer that runs the server.")
            if step == "pin":
                self._check(address, lambda: secrets.compare_digest(pin.encode("utf-8", "surrogatepass"), self.pin.encode()), "PIN not recognized.")
            self.set_password(password)
            return self._open()
