# M06 · Mock Interview Engine

The product's front door. Everything else in the platform is an input to this loop or an output of it.

The student drops in a job description. The engine plans a sequence of rounds with a time budget, runs each with a persona, probes every answer until understanding breaks, then exits gracefully. The engineering is mostly about timing, memory and knowing when to stop asking.

```bash
git clone https://github.com/WePrepare/Mock_Interview_Engine
cd Mock_Interview_Engine/Backend
python -m venv .venv && .venv/Scripts/python -m pip install -e ".[dev]"
.venv/Scripts/python -m pytest          # no network, no API key
cd .. && start_mock.bat                 # API on :8106
```

Nothing upstream is needed to boot, test or run a session. [`/v1/deps`](dependencies.txt) says which of M01, M02, M04, M05 and M13 are up, and a session narrows its scope around the ones that are not.

## Run

```bat
start_mock.bat
cd Backend && python -m pytest
```

Tests need no network and no API key.

## Status

Days 1 to 3 of the 15-day build order. A defend drill runs end to end on the live model: M01 hands over a claim, the ladder climbs the claim's own probes, exits gracefully when the reasoning stops holding, and produces notes. The full mock runs on a stub plan until day 5.

| Landed | |
|---|---|
| Session state | A fold over an append-only event log (`state.py`). Checkpoint, replay and "a report even if the checkpoint write failed" are one mechanism |
| `record()` | The only write path (`store.py`). `(session, turn, step)` is the idempotency key and `(session, seq)` the compare-and-swap |
| Orchestration | LangGraph behind our own interface, with no checkpointer of its own. `GET /v1/agents` publishes the registry and the compiled graph |
| Probe ladder | A pure function (`ladder.py`): rungs from each question's own follow-ups, graceful exit on a break, and steelman off until M13 can score it |
| Agents | `ProbeStrategist` (one structured call, with a rule fallback) and `TechnicalInterviewer` (adapts a rung to the student's words, screened for telegraphed verdicts as it streams) |
| Live surface | SSE pushed as events commit, four screens on `:5206`, and `m06Routes` exported for Platform_Shell |
| Identity | `ai_core.identity` on every route (`access.py`) |
| Upstreams | Live HTTP adapters for M01, M02, M04, M05 and M13, held to captured contracts by `test_contracts.py` |

147 tests and 19 release gates pass, ruff and `tsc` are clean, and no test opens a socket. Against the live account, a rung reaches the screen in about 2.0 s at p95 (AC-6.4 allows 2.5 s).

## System-design rounds (M08)

A `design` round in the plan is kept when M08 (the System Design Canvas, API 8108) answers its health check, and dropped with a sentence when it does not. The panel asks a problem from M08's bank (`adapters/live.py: LiveSystemDesign`, which holds `M08_INTERVIEWER_TOKEN`), M08's canvas opens above the answer box (`DesignRoom.tsx`, an iframe of M08's embed mode) and stays for the follow-ups, and each answer carries the student's words plus the design as text (`design.ts`, read through `GET /v1/interviews/{id}/design` so M08's key never reaches a browser). `M08_DESIGN_LEVEL` picks the problem level (default 2).

**Scoring.** A design round counts in the report when both modules share one key: set `M06_M13_SERVICE_KEY` to the same value in M06 and M13. M08's problems are not in M05, so M13 cannot look the question up. M06 gives each problem a stable id (`items.design_question_id`) and sends M13 the question with the request (`outbox.design_package`: stem, reference, key points), and M13 holds the answer to its `system_design` rubric (requirements, soundness of the design, trade-offs, clarity). M13 takes that package only under this key and only for that rubric. With no key set the round is still asked and recorded, nothing is sent, and the report says it was not scored.

## Design decisions worth knowing

- **Sequence numbers come from the validated state**, not from `max(seq)` read afterwards. Otherwise a tab that lost a race commits a second answer to one question. A test forces the race.
- **The provisional theta is never checkpointed.** M05 owns it and forbids persisting it. Two release gates enforce that.
- **Steelman is off in every mode.** The original ladder asked a deliberately false question that M13 could not score. A gate drives the ladder 10,000 times per mode to prove it cannot happen.
- **The stream is pushed, not polled.** Polling put the reader behind the writer's SQLite lock, so the first token arrived after the answer it previewed.
- **The route noun is `/v1/interviews`**, not `/v1/sessions`, because Platform_Shell proxies by first path segment and `sessions` belongs to M05. A gate holds M06's nouns against the shell's table.

## Layout

```
Backend/backend_M06_Mock_Interview_Engine/
  app.py          FastAPI app, /health, /status
  router.py       /v1 routes
  access.py       identity at router level
  contracts.py    the shapes M06 owns
  state.py        the fold
  store.py        record(), the only write path
  models.py       tables
  adapters/       M01, M02, M04, M05, M13 (live and fixture)
  fixtures/       fallback playlist; captured upstream contracts
  tests/
plan_in_depth/    spec, review, TODO
scripts/          launcher (services.txt is the one to edit)
```

## Before wiring another module to this one

Read `M06_REVIEW.md` Part 1. It lists every route M06 calls and every route that calls M06. Part 5 lists what M06 needs other modules to change. None of it blocks this repo.
