"""A student's calls go out on their own Groq key, from every path M06 has.

No socket: the request is caught where it would leave.
"""

from __future__ import annotations

import io
import json
import urllib.error
from concurrent.futures import ThreadPoolExecutor

import pytest
from ai_core import student_keys

from backend_M06_Mock_Interview_Engine import llm as llm_module
from backend_M06_Mock_Interview_Engine.llm import (
    JOB_GUARD,
    JOB_INTERVIEWER,
    JOB_NOTES,
    JOB_NOTES_FALLBACK,
    JOB_QBANK,
    JOB_QBANK_FALLBACK,
    JOB_STRATEGIST,
    NullLLM,
    OpenAICompatLLM,
    get_llm,
    set_llm,
)

SAVED = {"asha": "gsk_asha", "ben": "gsk_ben"}


class _Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


@pytest.fixture
def sent(monkeypatch):
    """Every (model, key) that would have reached Groq."""
    calls: list[tuple[str, str]] = []

    def urlopen(request, timeout):
        body = json.loads(request.data)
        calls.append((body["model"], request.get_header("Authorization").removeprefix("Bearer ")))
        if body.get("stream"):
            line = json.dumps({"choices": [{"delta": {"content": "Hello"}}]})
            return _Answer(f"data: {line}\n\ndata: [DONE]\n\n".encode())
        content = "0.1" if "guard" in body["model"] else '{"a": 1}'
        return _Answer(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

    monkeypatch.setenv("GROQ_API_KEYS", "gsk_platform_1,gsk_platform_2")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("STUDENT_KEYS", raising=False)
    monkeypatch.setattr(llm_module.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(
        student_keys,
        "_fetch",
        lambda who: student_keys.Lookup(key=SAVED.get(who), reason="" if who in SAVED else "none"),
    )
    student_keys.forget()
    yield calls
    student_keys.forget()


def _every_kind(client: OpenAICompatLLM) -> None:
    client.structured(job=JOB_STRATEGIST, system="s", user="u", schema={"type": "object"})
    client.classify(job=JOB_GUARD, text="t")
    list(client.stream(job=JOB_INTERVIEWER, system="s", user="u"))


def test_every_kind_of_call_uses_the_students_key(sent):
    with student_keys.acting_for("asha"):
        _every_kind(OpenAICompatLLM())
    assert len(sent) == 3 and {key for _, key in sent} == {"gsk_asha"}


def test_one_client_serving_many_students_never_mixes_them(sent):
    client = OpenAICompatLLM()

    def turn(who: str) -> None:
        with student_keys.acting_for(who):
            client.structured(job=JOB_STRATEGIST, system=who, user="u", schema={"type": "object"})

    for who in ("asha", "ben", "asha"):
        turn(who)
    assert [key for _, key in sent] == ["gsk_asha", "gsk_ben", "gsk_asha"]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(turn, ["asha", "ben"] * 20))
    assert sorted(key for _, key in sent[3:]) == ["gsk_asha"] * 20 + ["gsk_ben"] * 20


def test_without_a_student_the_platforms_keys_still_take_turns(sent):
    client = OpenAICompatLLM()
    for _ in range(2):
        client.structured(job=JOB_STRATEGIST, system="s", user="u", schema={"type": "object"})
    assert {key for _, key in sent} == {"gsk_platform_1", "gsk_platform_2"}


def test_required_and_no_key_sends_nothing_and_says_why(sent, monkeypatch):
    monkeypatch.setenv("STUDENT_KEYS", "required")
    with student_keys.acting_for("nobody"):
        client = OpenAICompatLLM()
        assert not client.available
        result = client.structured(
            job=JOB_STRATEGIST, system="s", user="u", schema={"type": "object"}
        )
    assert sent == [] and not result.ok and "Settings" in result.reason


def test_a_platform_with_no_key_still_serves_students_who_bring_one(sent, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEYS")
    monkeypatch.delenv("NVIDIA_API_KEYS", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.setattr(llm_module, "load_keys", lambda: [])
    try:
        assert isinstance(get_llm(refresh=True), NullLLM)
        monkeypatch.setenv("STUDENT_KEYS", "required")
        client = get_llm(refresh=True)
        with student_keys.acting_for("asha"):
            assert client.available
    finally:
        set_llm(None)


def test_a_used_up_day_is_not_asked_twice_and_is_passed_on(sent, monkeypatch):
    noted: list[tuple[str, str]] = []
    tries: list[str] = []

    def refuse(request, timeout):
        tries.append(json.loads(request.data)["model"])
        detail = b"Rate limit reached on requests per day (RPD): Limit 100, Used 100"
        raise urllib.error.HTTPError(request.full_url, 429, "x", {}, io.BytesIO(detail))

    monkeypatch.setattr(llm_module.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(student_keys, "_post_note", lambda who, kind: noted.append((who, kind)))
    with student_keys.acting_for("asha"):
        result = OpenAICompatLLM().structured(
            job=JOB_STRATEGIST, system="s", user="u", schema={"type": "object"}
        )
    # Each model has a day of its own: the other is asked once, neither twice.
    assert not result.ok and len(tries) == len(set(tries)) == 2
    for _ in range(50):
        if noted:
            break
        llm_module.time.sleep(0.02)
    assert noted == [("asha", "day_limit")]


def test_required_keeps_the_notes_off_the_platforms_other_provider(sent, monkeypatch):
    """The notes ask the writing tier first. It is on NVIDIA, where only the platform has a key."""
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi_platform")
    ask = dict(system="s", user="u", schema={"type": "object"})
    client = OpenAICompatLLM()
    with student_keys.acting_for("asha"):
        assert client.structured(job=JOB_NOTES, **ask).ok
        assert sent[-1][1] == "nvapi_platform"
        monkeypatch.setenv("STUDENT_KEYS", "required")
        del sent[:]
        for first, fallback in ((JOB_NOTES, JOB_NOTES_FALLBACK), (JOB_QBANK, JOB_QBANK_FALLBACK)):
            assert not client.structured(job=first, **ask).ok
            assert client.structured(job=fallback, **ask).ok
    assert [key for _, key in sent] == ["gsk_asha", "gsk_asha"]
    # The platform's own work, with no student in it, keeps the platform's keys.
    assert client.structured(job=JOB_NOTES, **ask).ok and sent[-1][1] == "nvapi_platform"
