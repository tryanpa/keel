import os
import tempfile

# Importing classroom.app builds the default app; keep its data out of the repo.
os.environ.setdefault("CLASSROOM_DATA", tempfile.mkdtemp(prefix="classroom-test-"))

PASSWORD = "maple river 42"


def teacher(state, **parts):
    """A client signed in to the admin pages, over an app made of these parts."""
    from fastapi.testclient import TestClient

    from classroom.app import create_app
    from classroom.auth import Auth

    auth = Auth(rounds=1)          # the real number of rounds would make every test slow
    auth.set_password(PASSWORD)
    c = TestClient(create_app(state, auth=auth, **parts))
    assert c.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    return c
