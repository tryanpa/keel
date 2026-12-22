"""The product's name. This is the only place in the code that spells it out.

Pages use {{APP_NAME}}, which the server fills in. The package, environment variables, service and data files
all have neutral names ("classroom"), so renaming the product means changing this line and the README title.
"""
import os

APP_NAME = os.environ.get("CLASSROOM_APP_NAME") or "Keel"
