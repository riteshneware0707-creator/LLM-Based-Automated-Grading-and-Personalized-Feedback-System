# LLM-Based Automated Grading and Personalized Feedback System

An end-to-end grading workspace for programming-submission PDFs. Teachers upload individual submissions or a batch ZIP, while students retrieve their results by registration number. The system returns extracted code, rubric-based marks, test evidence, static-analysis findings, confidence information, and targeted practice suggestions.

## What is implemented

- PDF ingestion and metadata extraction with PyMuPDF.
- Answer, rubric, reference-answer, and code-block extraction.
- Automatic language detection for Python, C, C++, and Java.
- Static analysis for syntax, structure, recursion, loops, conditionals, unused variables, and reference similarity.
- Test execution for Python, C, C++, and Java.
- Docker execution when available, with a local subprocess fallback for development.
- Evidence-based grading when an LLM is unavailable.
- Optional Gemini, Ollama, OpenAI, or Anthropic grading providers.
- Persistent ChromaDB retrieval for the question bank.
- SQLite storage for submissions, grades, review decisions, and analytics.
- Low-confidence review queue with teacher accept/override actions.
- Multi-question batch grading with question-by-question code, tests, marks, rubric breakdowns, and feedback.
- Persistent teacher marking for each question and end-to-end student result lookup by registration number.
- ChromaDB retrieval with automatic lexical fallback when the embedding stack is unavailable.
- Student and teacher views in the frontend.
- Exam Hall Light and Ink & Cream Dark visual themes (the only two themes).
- VS Code-style code viewer with syntax colors, language selection, line numbers, and collapse/expand controls.
- Animated upload, processing, and results transitions.

## Project layout

```text
backend/
  main.py                 FastAPI application and PDF pipeline endpoints
  pipeline.py             Extraction, retrieval, execution, and grading flow
  sandbox.py              Python/C/C++/Java test execution
  languages.py            Language normalization and detection
  static_analysis.py      Code analysis
  evaluation.py           LLM and evidence evaluators
  scoring_feedback.py     Rubric scoring and feedback
  retrieval.py            ChromaDB question-bank retrieval
  storage.py              SQLite persistence
  question_bank.json      Questions, rubrics, and test cases
frontend/
  src/App.jsx             Student/teacher application shell
  src/components/         Upload, progress, results, review, and code UI
  src/styles.css          Themes, layout, transitions, and responsive styles
samples/                  Sample submission PDFs and sample-generation tools
```

## Supported languages

The system supports Python, C, C++, and Java submissions. Language tags in fenced code blocks are respected; otherwise the backend detects the language from the extracted code.

Supported test modes:

- Call tests compare a function or method result with an expected value.
- Program tests run the student's own program with optional standard input and compare its output.

Local execution requires the matching toolchain:

| Language | Required tools |
| --- | --- |
| Python | Python 3.11+ |
| C | `gcc` |
| C++ | `g++` |
| Java | `java` and `javac` from a JDK |

## Run locally on Windows

Prerequisites: Python 3.11+, Node.js 18+, and npm.

### 1. Install backend dependencies

```powershell
cd "C:\Users\AAYUSH\OneDrive\Desktop\LLM-Based-Automated-Grading-and-Personalized-Feedback-System\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If `python` is unavailable, use `py` instead.

### 2. Start the backend

```powershell
cd "C:\Users\AAYUSH\OneDrive\Desktop\LLM-Based-Automated-Grading-and-Personalized-Feedback-System\backend"

# Use the project-local JDK when it exists.
$jdk = (Resolve-Path "..\.tools\jdk-17.0.21.1+2").Path
$env:JAVA_HOME = $jdk
$env:Path = "$jdk\bin;$env:Path"

$env:GRADING_LLM_PROVIDER = "evidence"
$env:GRADING_CHROMA_PATH = "$PWD\chroma_data"

.\.venv\Scripts\Activate.ps1
python -m uvicorn main:app --host 127.0.0.1 --port 8011
```

To use Gemini with this manual launch, set `GEMINI_API_KEY` and change the
provider line to `gemini` before starting. The key must stay in the backend
environment; do not put it in frontend variables or source files.

If Java is installed globally, set `JAVA_HOME` to that JDK instead. Java Runtime alone is not enough; `javac` must be available.

Check the backend at:

```text
http://127.0.0.1:8011/api/health
```

### 3. Start the frontend in a second terminal

```powershell
cd "C:\Users\AAYUSH\OneDrive\Desktop\LLM-Based-Automated-Grading-and-Personalized-Feedback-System\frontend"
npm install
npm run dev -- --host 127.0.0.1
```

Open the Vite URL shown in the terminal, normally:

```text
http://127.0.0.1:5173/
```

If port 5173 is busy, Vite may use 5174 or another available port.

## Linux/macOS quick start

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
GRADING_LLM_PROVIDER=evidence GRADING_CHROMA_PATH="$PWD/chroma_data" \
  python -m uvicorn main:app --host 127.0.0.1 --port 8011
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```

## LLM grading providers

The Windows `start-backend.ps1` launcher uses the deterministic evidence
evaluator when no hosted key is configured. To use Gemini, set the API key
before launching it; the launcher will select Gemini automatically.

In PowerShell, this prompts for the key without echoing it or putting it in
the command history, then makes it available only to the current shell:

```powershell
$secureKey = Read-Host "Gemini API key" -AsSecureString
$env:GEMINI_API_KEY = (New-Object System.Net.NetworkCredential("", $secureKey)).Password
$env:GEMINI_MODEL = "gemini-3.6-flash"
# Run from the repository root.
.\start-backend.ps1
```

Optional providers are available through environment variables:

- `GRADING_LLM_PROVIDER=gemini` with `GEMINI_API_KEY` (defaults to `gemini-3.6-flash`; override with `GEMINI_MODEL`)
- `GRADING_LLM_PROVIDER=ollama`
- `GRADING_LLM_PROVIDER=openai`
- `GRADING_LLM_PROVIDER=anthropic`

For Ollama, install Ollama and pull a coding model such as:

```bash
ollama pull qwen2.5-coder:7b
```

Hosted providers additionally require their corresponding API key. Student identifiers are not included in LLM prompts.
Each grading result records `evaluator_provider` and `evaluator_model`.
If an LLM call fails and evidence grading is used instead, both fields report
`evidence` so that fallback grades are not attributed to the model.

Gemini Developer API free-tier access and quotas depend on the account and can
change; verify current limits in Google AI Studio. Google may use free-tier
requests to improve its products, so get institutional approval and review
student-data requirements before sending submissions. For production hosting,
store `GEMINI_API_KEY` in the host's secret environment and set
`GRADING_LLM_PROVIDER=gemini`; do not commit it to `render.yaml` or the repo.

Fine-tuning is a separate follow-up: the Gemini Developer API/AI Studio does
not currently offer model fine-tuning. Google Cloud Vertex AI offers tuning
for supported models as a separate cloud service with its own availability
and pricing. Before tuning, curate consented, teacher-corrected examples and
keep a held-out set to measure grading quality. Treat this as a separate,
explicit data and deployment decision.

The HTTP endpoint that exported calibration examples is disabled until
teacher authorization is implemented. Internal grading can still use existing
faculty corrections as few-shot examples.

For an offline score-level benchmark, prepare a separate held-out CSV with
exactly these columns: `predicted_score`, `teacher_score`, and `max_score`.
Use de-identified score values only; do not include student names, IDs, code,
or other submission content. From the repository root, run:

```powershell
python .\backend\evaluate_grades.py "C:\private-data\teacher-verified.csv"
```

The report includes mean absolute error in marks and percent of the available
marks, mean signed bias, and exact-agreement rate. It does not evaluate
criterion-level marks or generate model predictions.

## ChromaDB retrieval

ChromaDB is included in `backend/requirements.txt`. By default, the persistent local index is stored at:

```text
backend/chroma_data/
```

Configuration:

```text
GRADING_CHROMA_PATH       Persistent storage directory
GRADING_CHROMA_COLLECTION Chroma collection name
```

The system can fall back to lexical question matching if semantic retrieval cannot initialize.

## API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Service health check |
| POST | `/api/submissions` | Upload a PDF and run the complete pipeline |
| POST | `/api/batch-submissions` | Upload a ZIP of registration-number PDFs and grade the batch |
| POST | `/api/extract` | Extract PDF content and code |
| POST | `/api/grade` | Grade an existing extraction |
| POST | `/api/analyze` | Run standalone static analysis |
| GET | `/api/submissions/{id}` | Retrieve a stored submission |
| GET | `/api/review-queue` | List low-confidence submissions |
| POST | `/api/review-queue/{id}/override` | Accept or override a review item |
| GET | `/api/analytics` | View grading analytics |
| GET | `/api/students/{regno}` | Student result lookup by registration number |
| POST | `/api/students/{regno}/teacher-marking` | Persist teacher marks and review comments |

The frontend proxies `/api` requests to `http://localhost:8011` during development.

For a hosted deployment, set `VITE_API_URL` to the public backend URL. When it is
unset, the frontend uses same-origin `/api` requests, which is appropriate for
local development through the Vite proxy.

### Grading safeguards

- Individual PDFs, rubric files, and PDFs inside a batch are limited to 20 MiB.
  Unreadable and password-protected PDFs are rejected; scanned PDFs need OCR,
  which is not included.
- Batch ZIP archives are limited to 100 MiB and 200 PDF entries.
- If no code is extracted, grading is stopped and no grade is saved. The
  response asks the uploader to check the file and notes that scanned code
  pages need OCR.
- Code without an assignment question or rubric is also rejected, unless the
  teacher provides a rubric for the batch. This prevents context-free code
  documents from receiving a grade.
- Unparseable rubric text uses the default rubric and requires faculty review.
  Batch rubric marks must be finite and positive. LLM results with missing,
  duplicate, non-finite, or unknown criterion marks use the evidence fallback.
- Batch ZIPs must contain at least one PDF, use registration-number filenames,
  and contain at most one PDF for each registration number. Entries exceeding
  the individual PDF limit are rejected before their contents are read.
- `GRADING_CRITERION_WEIGHTS`, when configured, must be a JSON object with
  finite, non-negative weights; at least one criterion must have a positive
  weight.

## Generate and try sample PDFs

```bash
cd backend
python ../samples/generate_samples.py
```

Generated PDFs are written to `samples/`. Upload one through the frontend to test extraction, grading, and the results interface.

## Tests and build checks

Backend tests:

```bash
cd backend
python -m pytest -q
```

Frontend production build:

```bash
cd frontend
npm run build
```

## Production deployment

The application uses a two-service deployment model:

```text
Vercel  -> React/Vite frontend
Render  -> FastAPI backend, PDF processing, grading, and storage
```

Vercel is not used for the Python grading service because grading performs PDF
and ZIP processing, sandboxed program execution, and database operations.

### Deploy the backend to Render

The repository includes `render.yaml` and `Dockerfile`. Create a Render Web
Service from this repository and deploy the `main` branch. The service starts
the backend using the Render-provided `PORT` value. Recommended environment
variables are:

| Variable | Value |
| --- | --- |
| `GRADING_LLM_PROVIDER` | `evidence` |
| `GRADING_REQUIRE_DOCKER` | `false` |
| `GRADING_ALLOW_SUBPROCESS_FALLBACK` | `true` |

After deployment, verify the backend at:

```text
https://llm-based-automated-grading-and.onrender.com/api/health
```

### Deploy the frontend to Vercel

Import the repository into Vercel with these settings:

| Setting | Value |
| --- | --- |
| Root directory | `frontend` |
| Build command | `npm run build` |
| Output directory | `dist` |

The production frontend is available at:

[https://frontend-zeta-blond-j281u8bbel.vercel.app](https://frontend-zeta-blond-j281u8bbel.vercel.app)

The backend is available at:

[https://llm-based-automated-grading-and.onrender.com](https://llm-based-automated-grading-and.onrender.com)

The Vercel project uses a same-origin `/api/*` rewrite to the Render backend.
For a separate Vercel project, set this production environment variable instead:

```text
VITE_API_URL=https://<render-service>.onrender.com
```

The backend must allow the Vercel origin through `GRADING_CORS_ORIGINS` when
the frontend and backend are hosted on different domains. Use a comma-separated
list for multiple origins, for example:

```text
GRADING_CORS_ORIGINS=https://<vercel-project>.vercel.app,http://localhost:5173
```

Redeploy the frontend after changing `VITE_API_URL`. Confirm the deployed
frontend is online and that the backend health endpoint returns a JSON response
containing `"status":"ok"` and `"version":"multi-question-questions-array"`.

## Security and deployment notes

The local/subprocess fallback is not a security boundary against malicious student code. The current Render deployment uses it because the Render web service does not provide a Docker daemon. For a hardened production environment, use a dedicated runner with Docker available and set:

```text
GRADING_REQUIRE_DOCKER=true
```

The Docker runner disables networking, limits resources, uses a read-only filesystem, drops capabilities, and runs as an unprivileged user. Scanned PDFs require OCR, which is not included. SQLite is used for zero-setup local development; production deployments should use durable storage and a reachable Docker engine.

