"""Create or replace the admin password, on the computer that runs the server:  python tools/set_password.py

Use it when the password is forgotten. It works while the server is running, and signs out every device.
"""
import argparse
import getpass
import os
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from classroom.auth import Auth, AuthError, problem_with  # noqa: E402


def data_folder() -> Path:
    """The same folder the server uses: CLASSROOM_DATA from the environment or .env, else ./data."""
    value = os.environ.get("CLASSROOM_DATA", "")
    if not value and (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("CLASSROOM_DATA="):
                value = "".join(shlex.split(line.split("=", 1)[1], comments=True)[:1])
    return ROOT / (value or "data")          # an absolute path stays as it is


def main() -> None:
    ap = argparse.ArgumentParser(description="Create or replace the admin password.")
    ap.add_argument("--if-missing", action="store_true", help="do nothing when there is already a password")
    args = ap.parse_args()
    auth = Auth(data_folder() / "password.json")
    try:
        if args.if_missing and auth.is_set:
            print("  (keeping your existing admin password)")
            return
    except AuthError:
        pass                                 # a damaged file: replace it
    while True:
        password = getpass.getpass("  New admin password (nothing shows as you type): ")
        why = problem_with(password)
        if why:
            print(f"  {why}")
        elif getpass.getpass("  Type it again: ") != password:
            print("  Those didn't match.")
        else:
            break
    auth.set_password(password)
    print("  Saved. Sign in with it on the Admin page.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("\n  Nothing was changed.")
