"""M06 — Mock Interview Engine · standalone application.

Runs this module ALONE on its reserved port:

    uvicorn backend_M06_Mock_Interview_Engine.app:app --reload --port 8106

The same router is also mounted into the gateway on :8000. Identical behaviour
either way. Ports: PORTS.txt.

Nothing upstream is needed to boot. `/v1/deps` says which modules are up, and
a session narrows its scope around the ones that are not (spec §10).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from ai_core import capacity
from ai_core.db import create_all, engine
from ai_core.modules_meta import ModuleStatus, module_status
from ai_core.schema_repair import ensure_schema
from ai_core.signed_identity import install_from_env
from ai_core.student_keys import ActingStudentMiddleware
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import MODULE_ID, PROMPT_VERSION, store, sweeper
from . import models as _models  # noqa: F401 - registers tables
from .adapters import get_upstreams
from .broker import broker
from .keys import load_keys
from .llm import get_llm
from .personas import personas
from .public import public_event
from .router import router, session_factory

log = logging.getLogger("uvicorn.error")


def _publish(event) -> None:
    """Every event this process writes, straight to the live streams.

    The stream could poll the log for these, and did: a reader competing with
    the writer for SQLite's lock meant the interviewer's "live" tokens arrived
    after the answer they were previewing. Pushing them costs nothing and the
    periodic sweep still covers another process's writes.
    """
    public = public_event(event)
    if public is not None:
        broker.publish(event.session_id, {"event": public})


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # With IDENTITY_SECRET set (the shell's), only the shell's signed X-Identity names
    # a caller; X-Role and X-Candidate-Id no longer do (FINDINGS B2). A deployment sets
    # AI_REQUIRE_SIGNED_IDENTITY=1 so a missing secret stops the boot, here, loudly.
    install_from_env()
    # An answer waits seconds for the model, in a thread. The usual 40 are 40 students.
    capacity.install()
    load_keys()
    # §6.7: a persona file missing a parameter, or carrying a line the guard
    # refuses, fails the BOOT — here, loudly — rather than a session later.
    log.info("M06 personas: %s", ", ".join(sorted(personas())))
    store.NOTIFY = _publish
    # create_all() makes missing TABLES and ignores existing ones, so a model
    # that gained a field leaves an older dev.db one column short and the next
    # query 500s. ensure_schema() adds those columns, additively.
    create_all()
    for change in ensure_schema(engine):
        log.info("schema: added missing column %s", change)
    log.info("M06 ready — prompt version %s", PROMPT_VERSION)
    # Delivery is retried by a worker, not only by whoever happened to be
    # holding the request that created it (sweeper.py).
    with sweeper.running(session_factory(), get_upstreams, get_llm):
        yield
    store.NOTIFY = None


app = FastAPI(title="M06 — Mock Interview Engine", version="0.1.0", lifespan=lifespan)

#: Loopback origins only. Browsers reach this API through a same-origin proxy
#: (the platform shell, or this module's own Vite dev server), so CORS is never
#: what lets the product work. Open to every origin ("*") with the identity
#: headers allowed, any website a student had open could call this API on
#: their machine and claim to be anyone (Deployment_Analysis FINDINGS B4).
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

#: Every model call a student's request makes uses that student's own Groq key when
#: they saved one (`ai_core.student_keys`). The sweeper says whose work it does itself.
app.add_middleware(ActingStudentMiddleware)

app.include_router(router)


@app.get("/health", tags=["meta"])
def health() -> dict[str, str]:
    return {"status": "ok", "module": MODULE_ID, "prompt_version": PROMPT_VERSION}


@app.get("/status", response_model=ModuleStatus, tags=["meta"])
def status() -> ModuleStatus:
    return module_status(MODULE_ID)
