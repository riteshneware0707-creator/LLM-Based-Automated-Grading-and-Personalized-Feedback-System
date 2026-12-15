# LLM-Based Automated Grading and Personalized Feedback System

End-to-end MVP of the team's 12-module architecture: a student uploads a
submission PDF and receives a rubric-based grade with evidence-backed
feedback, while low-confidence gradings route to a faculty review queue.

## Pipeline

| Module | Implementation |
| --- | --- |
| 0 Frontend | React + Monaco viewer, sections panel, pipeline stepper, student/teacher dashboards (`frontend/`) |
| 1 Input ingestion | PyMuPDF PDF reading with signature/size/encryption checks (`backend/main.py`) |
| 2 Answer/code extraction | Section detection + code extraction, watermark cleanup |
| 3 Rubric & reference retrieval | Rubric text → structured criteria; question-bank matching (`backend/rubric.py`, `question_bank.json`) |
| 4 Static analysis | Python `ast`: syntax, structure, complexity flags, AST similarity (`backend/static_analysis.py`) |
| 5 Sandboxed execution | Test-case runner; Docker when available, rlimited subprocess fallback (`backend/sandbox.py`) |
| 6 LLM evaluation | OpenAI/Anthropic when a key is set; deterministic evidence evaluator otherwise (`backend/evaluation.py`) |
| 7 Scoring | Weighted rubric totals (`backend/scoring_feedback.py`) |
| 8 Confidence check | Rule-based flags: evidence disagreement, syntax errors, borderline scores |
| 9 Feedback | Student feedback + teacher class summary |
| 10 Topic suggestion | Weak-topic → practice mapping from the question bank |
| 11 Storage & analytics | SQLite (PostgreSQL-portable schema): submissions, grades, overrides (`backend/storage.py`) |
| 12 Continuous learning | Faculty overrides stored and fed back as few-shot calibration examples |

## Run locally

Prerequisites: Python 3.11+ and Node.js 18+.

**Backend** (terminal 1):

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --port 8011
```

**Frontend** (terminal 2):

```bash
cd frontend
npm install
npm run dev   # open http://127.0.0.1:5173
```

On Windows, if `python` is not found, use `py` instead
(`py -m venv .venv`). The frontend proxies `/api` to the backend,
so keep both terminals running.

## Try it with sample submissions

Generate two ready-made test PDFs (a correct solution and one with a
hidden edge-case bug), then upload them in the UI:

```bash
cd backend && python ../samples/generate_samples.py   # writes samples/*.pdf
```

Expected results: `sample-calculate-total.pdf` → 10/10;
`sample-factorial.pdf` → 8.5/10 (hidden `factorial(0)` test fails
with a recursion error, flagged as a weak topic).

## Production deploy (single service)

The backend also serves the built frontend when `frontend/dist`
exists, so the whole system deploys as one service. A `Dockerfile`
and a Render blueprint (`render.yaml`) are included; on Render,
create a Blueprint from this repo and deploy.

## Enable real LLM grading (optional)

Without a key, Module 6 uses the deterministic evidence evaluator
(test pass-rate + AST evidence), so the system runs fully offline.
To use an LLM, set one key before starting the backend:

```bash
export OPENAI_API_KEY=...        # or ANTHROPIC_API_KEY=...
export GRADING_LLM_PROVIDER=openai   # optional; auto-detected otherwise
```

LLM failures fall back to the evidence evaluator automatically.
Student identifiers are not included in LLM prompts.

## API

- `POST /api/submissions` — full pipeline: PDF → extraction + grade
- `POST /api/extract` — extraction only (Modules 1-2, includes Module 4 analysis)
- `POST /api/grade` — grade an existing extraction result
- `POST /api/analyze` — Module 4 standalone
- `GET /api/submissions/{id}` — stored submission + grade
- `GET /api/review-queue` — low-confidence gradings awaiting faculty
- `POST /api/review-queue/{id}/override` — accept/override (feeds Module 12)
- `GET /api/analytics` — submission counts, average score, pending reviews

## Tests

```bash
cd backend && python -m pytest -q
```

## Known MVP limits

- Python submissions only (Tree-sitter multi-language is phase 2)
- Scanned PDFs need OCR (not included); selectable-text PDFs only
- Subprocess sandbox fallback is not a security boundary — use Docker in production
- SQLite for zero-setup local runs; schema ports to PostgreSQL
- ChromaDB uses a local persistent index by default; configure a durable production volume

## ChromaDB retrieval

ChromaDB is installed as a backend requirement and stores the question-bank
index persistently under `backend/chroma_data/` by default. Set
`GRADING_CHROMA_PATH` to a durable volume in production and optionally set
`GRADING_CHROMA_COLLECTION` to isolate environments. The first semantic query
may download Chroma's default embedding model; allow network access during
initialization or use the documented lexical fallback in restricted CI.
