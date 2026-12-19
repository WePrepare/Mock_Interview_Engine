"""A student with no saved key is told so before the first question (R4 B4, 2026-12-20).

With STUDENT_KEYS=required the interviewer and the answer checker run on the student's
own key. A student with none started anyway: the session wrapped up after one question,
"because the interviewer's model kept failing", and the report said "the answer checker
was unavailable" for every answer, while the answers were "scored as usual". Now the
start is refused with a sentence that says what to do, and the session waits, planned.
"""

from __future__ import annotations

import pytest
from ai_core import student_keys

from backend_M06_Mock_Interview_Engine.router import KEY_NEEDED


def _planned(client, headers) -> str:
    created = client.post("/v1/interviews", json={"minutes": 30}, headers=headers)
    assert created.status_code == 201, created.text
    return created.json()["id"]


@pytest.fixture
def keys_required(monkeypatch):
    monkeypatch.setenv("STUDENT_KEYS", "required")
    found = {"value": student_keys.Lookup(reason="none_saved")}
    monkeypatch.setattr(student_keys, "lookup", lambda _who: found["value"])
    return found


def test_no_saved_key_refuses_the_start_and_says_what_to_do(client, as_student, keys_required):
    sid = _planned(client, as_student)
    refused = client.post(f"/v1/interviews/{sid}/start", headers=as_student)
    assert refused.status_code == 409
    assert refused.json()["detail"] == KEY_NEEDED
    assert "Settings" in KEY_NEEDED and "Groq key" in KEY_NEEDED
    assert client.get(f"/v1/interviews/{sid}", headers=as_student).json()["status"] == "planned"

    keys_required["value"] = student_keys.Lookup(key="gsk_saved_now")
    started = client.post(f"/v1/interviews/{sid}/start", headers=as_student)
    assert started.status_code == 200
    assert started.json()["status"] == "live"


def test_m04_down_is_not_no_key(client, as_student, keys_required):
    keys_required["value"] = student_keys.Lookup(reason="unreachable")
    sid = _planned(client, as_student)
    assert client.post(f"/v1/interviews/{sid}/start", headers=as_student).status_code == 200


def test_a_live_session_is_never_refused_on_reconnect(client, as_student, keys_required):
    keys_required["value"] = student_keys.Lookup(key="gsk_saved")
    sid = _planned(client, as_student)
    assert client.post(f"/v1/interviews/{sid}/start", headers=as_student).status_code == 200
    keys_required["value"] = student_keys.Lookup(reason="none_saved")  # removed meanwhile
    again = client.post(f"/v1/interviews/{sid}/start", headers=as_student)
    assert again.status_code == 200
    assert again.json()["status"] == "live"


def test_without_required_keys_nothing_changes(client, as_student, monkeypatch):
    monkeypatch.delenv("STUDENT_KEYS", raising=False)
    monkeypatch.setattr(
        student_keys, "lookup", lambda _who: student_keys.Lookup(reason="none_saved")
    )
    sid = _planned(client, as_student)
    assert client.post(f"/v1/interviews/{sid}/start", headers=as_student).status_code == 200
