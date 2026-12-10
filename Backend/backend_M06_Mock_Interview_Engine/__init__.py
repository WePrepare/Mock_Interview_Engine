"""M06 — Mock Interview Engine.

Spec: plan_in_depth/M06_Mock_Interview_Engine.md (Revision 2). The review that
produced it, M06_REVIEW.md, is the document to read before changing a contract
with another module: every one of them was checked against that module's
shipped code.
"""

import os as _os
from pathlib import Path as _Path

# The database sits beside Backend/ wherever the server is started from (2026-12-10, register D2).
# Platform_Core's default, sqlite:///./dev.db, followed the working directory, so a server started
# from another folder came up on a new, empty database. Set before Platform_Core reads it, which is
# at its first import; DATABASE_URL, when set, still wins.
_os.environ.setdefault(
    "DATABASE_URL", f"sqlite:///{(_Path(__file__).resolve().parent.parent / 'dev.db').as_posix()}"
)


MODULE_ID = "M06"
PROMPT_VERSION = "m06-2026.09.16"
