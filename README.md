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
| 4 Static analysis | Python `ast` / C-C++-Java structural pass: syntax, structure, complexity flags, similarity to reference (`backend/static_analysis.py`, `backend/languages.py`) |
| 5 Sandboxed execution | Test-case runner for Python/C/C++/Java; Docker when available, rlimited subprocess fallback (`backend/sandbox.py`) |
| 6 LLM evaluation | Local Ollama/Qwen by default; optional OpenAI/Anthropic; deterministic evidence fallback (`backend/evaluation.py`) |
| 7 Scoring | Weighted rubric totals (`backend/scoring_feedback.py`) |
| 8 Confidence check | Rule-based flags: evidence disagreement, syntax errors, borderline scores |
| 9 Feedback | Student feedback + teacher class summary |
| 10 Topic suggestion | Weak-topic → practice mapping from the question bank |
| 11 Storage & analytics | SQLite (PostgreSQL-portable schema): submissions, grades, overrides (`backend/storage.py`) |
| 12 Continuous learning | Faculty overrides stored and fed back as few-shot calibration examples |

## Supported languages

Submissions may be Python, C, C++ or Java. The language is taken from a
fenced code block's tag when present (```c++, ```java, ...) and otherwise
detected from the extracted code (`backend/languages.py`); unfenced code
in the student-answer section is extracted for all four languages.

Test cases work the same way in every language:

- Call tests — `{"call": "add(2, 3)", "expected": 5}`: the call's return
  value is compared with `expected`. For C/C++ a harness `main` is
  generated (a student `main` is renamed out of the way); for Java an
  unqualified call is resolved against the student's class, static or
  instance method alike.
- Program tests — `{"stdin": "2 3\n", "expected": "5"}`: the student's
  own `main`/script runs with that stdin and its stdout is compared.

Local execution needs the matching toolchain on PATH (`gcc`, `g++`,
`javac`/`java`); without it, that language's tests report the missing
compiler instead of failing the student. With Docker, each language runs
in its own toolchain image (`python:3.12-slim`, `gcc:13`,
`eclipse-temurin:21-jdk`).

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

Generate ready-made test PDFs, then upload them in the UI:

```bash
cd backend && python ../samples/generate_samples.py   # writes samples/*.pdf
```

Expected results: `sample-calculate-total.pdf` → 10/10;
`sample-factorial.pdf` → 8.5/10 (hidden `factorial(0)` test fails
with a recursion error, flagged as a weak topic);
`sample-factorial-c.pdf`, `sample-factorial-cpp.pdf` and
`sample-factorial-java.pdf` → 10/10 each, with the student code left
unfenced so extraction and language detection are exercised (execution
needs the matching compiler locally, or Docker).

## Production deploy (single service)

The backend also serves the built frontend when `frontend/dist`
exists, so the whole system deploys as one service. A `Dockerfile`
and a Render blueprint (`render.yaml`) are included; on Render,
create a Blueprint from this repo and deploy.

## LLM grading

When no hosted API key is configured, Module 6 uses the local Qwen2.5-Coder
7B model through Ollama. It is free to run locally and does not require an
API key. Install
[Ollama](https://ollama.com/download), then download the model once:

```bash
ollama pull qwen2.5-coder:7b
```

Start Ollama before starting the backend. The default model is
`qwen2.5-coder:7b`; override it with `OLLAMA_MODEL` or point
`OLLAMA_BASE_URL` at a different Ollama server. To select a hosted provider
instead, set `GRADING_LLM_PROVIDER=openai` or `GRADING_LLM_PROVIDER=anthropic`
and provide its API key. The Anthropic provider defaults to Claude Sonnet 5.5.

If Ollama is unavailable or grading fails, the pipeline falls back to the
deterministic evidence evaluator. The Qwen model is open-weight and can be
fine-tuned later; this change adds inference only, not training. See the
[Ollama model page](https://ollama.com/library/qwen2.5-coder:7b) and
[Qwen model card](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct).
Fine-tuning will use the original Hugging Face checkpoint; the Ollama
quantized model is for local inference.
Student identifiers are not included in LLM prompts.

## Sandboxed code execution

Local development automatically uses Docker when available and otherwise
uses the subprocess fallback. The fallback is not a security boundary.
Production images set `GRADING_REQUIRE_DOCKER=true`; if Docker is missing or
its daemon is unreachable, grading returns HTTP 503 instead of running
student code without isolation. The Docker runner disables networking,
limits memory, CPU, and process count, uses a read-only mount and filesystem,
drops Linux capabilities, and runs as an unprivileged user.

The current Render container does not provide a Docker daemon. Configure a
reachable Docker engine and Docker client for that deployment before expecting
submissions to grade; until then, fail-closed behavior is intentional.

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

- Python, C, C++ and Java submissions; other languages are extracted and labelled but not analysed or executed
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
