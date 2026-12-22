import os
import tempfile

# Importing classroom.app builds the default app; keep its data out of the repo.
os.environ.setdefault("CLASSROOM_DATA", tempfile.mkdtemp(prefix="classroom-test-"))
