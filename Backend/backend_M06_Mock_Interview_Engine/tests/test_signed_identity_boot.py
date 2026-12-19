"""M06 believes the shell's signed X-Identity once IDENTITY_SECRET is set.

`install_from_env` is Platform_Core's (ai_core.signed_identity); this pins that M06's
startup calls it, and that a deployment that requires it cannot boot without it.
"""

from __future__ import annotations

import asyncio
import time
from contextlib import contextmanager

import pytest
from ai_core import identity
from ai_core.signed_identity import make_resolver

from backend_M06_Mock_Interview_Engine import app as app_module

SECRET = "m" * 32


@pytest.fixture(autouse=True)
def _quiet_startup(monkeypatch):
    """Boot touches the database, the keys and the sweeper; none matter here."""

    @contextmanager
    def no_sweeper(*_args):
        yield

    monkeypatch.setattr(app_module, "create_all", lambda: None)
    monkeypatch.setattr(app_module, "ensure_schema", lambda _engine: [])
    monkeypatch.setattr(app_module, "load_keys", lambda: None)
    monkeypatch.setattr(app_module.sweeper, "running", no_sweeper)
    monkeypatch.setattr(identity, "AUTH_MODE", "dev")
    identity.set_resolver(None)
    yield
    identity.set_resolver(None)


def _boot() -> None:
    async def run() -> None:
        async with app_module.lifespan(app_module.app):
            pass

    asyncio.run(run())


def _boot_and_ask(headers: dict[str, str]):
    seen = {}

    async def run() -> None:
        async with app_module.lifespan(app_module.app):
            seen["principal"] = identity.principal_from_headers(headers)

    asyncio.run(run())
    return seen["principal"]


def test_boot_with_a_secret_stops_believing_x_role(monkeypatch):
    monkeypatch.setenv("IDENTITY_SECRET", SECRET)
    assert _boot_and_ask({"X-Role": "admin", "X-Candidate-Id": "someone"}) is None


def test_boot_with_a_secret_believes_the_signed_identity(monkeypatch):
    import base64
    import hashlib
    import hmac
    import json

    monkeypatch.setenv("IDENTITY_SECRET", SECRET)
    body = (
        base64.urlsafe_b64encode(
            json.dumps({"role": "student", "sub": "s-1", "exp": int(time.time()) + 30}).encode()
        )
        .rstrip(b"=")
        .decode()
    )
    mac = hmac.new(SECRET.encode(), f"v1.{body}".encode(), hashlib.sha256).digest()
    header = f"v1.{body}." + base64.urlsafe_b64encode(mac).rstrip(b"=").decode()
    principal = _boot_and_ask({"X-Identity": header})
    assert principal is not None and principal.candidate_id == "s-1"
    assert make_resolver(SECRET) is not None


def test_boot_without_a_secret_keeps_dev_trust_for_a_laptop(monkeypatch):
    monkeypatch.delenv("IDENTITY_SECRET", raising=False)
    monkeypatch.delenv("AI_REQUIRE_SIGNED_IDENTITY", raising=False)
    principal = _boot_and_ask({"X-Role": "student", "X-Candidate-Id": "d-1"})
    assert principal is not None and principal.candidate_id == "d-1"


def test_a_deployment_that_requires_it_does_not_boot_without_it(monkeypatch):
    monkeypatch.delenv("IDENTITY_SECRET", raising=False)
    monkeypatch.setenv("AI_REQUIRE_SIGNED_IDENTITY", "1")
    with pytest.raises(RuntimeError, match="IDENTITY_SECRET"):
        _boot()
