# System design round in the mock interview: status

Written 2026-12-11.

## Done
- "Design on a canvas" option on the mock setup page.
- A job description with a design round also gets one (tested by code only).
- The panel gives a problem; the canvas appears inside the interview room.
- Follow-ups come from the problem's prepared questions.
- The interview notes show what was covered and missed, plus the diagram as text.
- A student can no longer score or open the reference answer during an interview.
- Tests: mock backend 852, mock frontend 46, canvas 64, all passing when last run.

## Left to do
- [ ] Push the canvas branch, then open pull requests into `main` (canvas first). The mock interview branch is pushed.
- [ ] Test with a real model key. AI follow-ups and AI grading are untested.
- [ ] Try live: a job description with a design round, stopping the canvas mid-interview, voice answers.
- [ ] Try inside `Platform_Shell`. It points M15 at a missing `../Final_Year_Project` folder, which may stop it starting.
- [ ] Fix the plan screen text "Every question is on design canvas" (wrong for the warm-up).
- [ ] Make the room need less scrolling (the canvas is tall).
- [ ] The canvas's own "Interview" tab stays empty, since questions are asked in the room.
- [ ] Without the question bank (M05), the warm-up can say a raw ID such as `fb_complexity_of_a_loop` (backup questions, not changed by this work).

## Limits
- The canvas problems are all marked `draft` (not reviewed by a person).
- Design results appear in the notes only; they do not update the skill graph.

## Settings

| Setting | Where | Needed for |
|---|---|---|
| `INTERVIEWER_TOKEN` | canvas | Required. Any secret you choose. |
| `M08_INTERVIEWER_TOKEN` | mock API | Required. Same value as above. |
| `M08_BASE_URL` | mock API | Only if the canvas is not at `http://127.0.0.1:8787`. |
| `GROQ_API_KEY` | mock API | AI interviewer. |
| `ANTHROPIC_API_KEY`, or `OPENAI_API_KEY` | canvas | AI grading. Without one, keyword matching. |

Groq for grading may work through `OPENAI_API_KEY`, `OPENAI_BASE_URL=https://api.groq.com/openai/v1`
and `OPENAI_MODEL`. Untested; check with `npm run check-grader -w @sdc/api`.

Do not put keys or tokens in files you commit.

## How to run (three terminals, from `FInal Year Project`)

1. Canvas:

       cd System_Design_Canvas
       INTERVIEWER_TOKEN=your-secret ./start.sh

2. Mock API (the first two commands are only needed once):

       cd Mock_Interview_Engine/Backend
       uv venv .venv
       uv pip install --python .venv/bin/python -e ../../Platform_Core/python fastapi sqlmodel "uvicorn[standard]" pyyaml "langgraph>=1.2,<2" reportlab
       M08_INTERVIEWER_TOKEN=your-secret .venv/bin/python -m uvicorn backend_M06_Mock_Interview_Engine.app:app --port 8106

3. Mock web app (`npm install` is only needed once):

       cd Mock_Interview_Engine/Frontend
       npm install
       npm run dev

Then open http://localhost:5206/mock, choose "Design on a canvas" and 30 minutes.

