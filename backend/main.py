import ast
import re
import unicodedata
from collections import Counter
from typing import Any

import pymupdf as fitz
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from sandbox import SandboxUnavailableError
import storage
from pipeline import grade_extraction
from static_analysis import analyze_code

app = FastAPI(title="Automated Grading — PDF Ingestion", version="0.1.0")


@app.exception_handler(SandboxUnavailableError)
async def sandbox_unavailable(
    _request: Request, error: SandboxUnavailableError
) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(error)})


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

MAX_PDF_SIZE = 20 * 1024 * 1024
SECTION_LABELS = {
    "question": ("question", "problem statement", "problem"),
    "rubric": ("rubric", "grading criteria", "marking scheme"),
    "answer_key": ("answer key", "reference answer", "model answer"),
    "student_answer": (
        "student answer",
        "answer",
        "student submission",
        "student code",
        "submitted code",
        "source code",
        "your answer",
        "your solution",
        "code solution",
        "solution",
        "submission",
        "code",
        "program",
    ),
}
_LABEL_PATTERN = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*[.)]?\s*)?"
    r"(question|problem statement|problem|rubric|grading criteria|marking scheme|"
    r"answer key|reference answer|model answer|student answer|student submission|"
    r"student code|submitted code|source code|your answer|your solution|"
    r"code solution|solution|submission|answer|code|program)\s*:?\s*(.*)$",
    re.IGNORECASE,
)
_WATERMARK_ID_PATTERN = re.compile(r"\d{2}[A-Z]{2,}\d{3,}")
_CODE_FENCE_PATTERN = re.compile(r"```([^\n`]*)\n?(.*?)```", re.DOTALL)
_CODE_LABEL_PATTERN = re.compile(
    r"^\s*(?:(?:student|submitted|source)\s+)?"
    r"(?:code|program|implementation|solution|answer)\s*:?\s*$",
    re.IGNORECASE,
)


def normalize_text(text: str) -> str:
    """Normalize common PDF/OCR artifacts while preserving line structure."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x0c", "\n")
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u00a0", " ")
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def _label_key(label: str) -> str | None:
    normalized_label = re.sub(r"\s+", " ", label.strip().lower())
    for key, aliases in SECTION_LABELS.items():
        if normalized_label in aliases:
            return key
    return None


def extract_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current_key: str | None = None
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        match = _LABEL_PATTERN.match(line)
        heading_lines = 1
        if not match and index + 1 < len(lines):
            match = _LABEL_PATTERN.match(f"{line.strip()} {lines[index + 1].strip()}")
            if match:
                heading_lines = 2

        key = _label_key(match.group(1)) if match else None
        if key:
            current_key = key
            sections.setdefault(key, [])
            if match and match.group(2).strip():
                sections[key].append(match.group(2).strip())
            index += heading_lines
            continue
        if current_key:
            sections[current_key].append(line)
        index += 1
    return {
        key: "\n".join(lines).strip()
        for key, lines in sections.items()
    }


_METADATA_LABELS = (
    r"student(?:\s+name)?|name\s+of\s+student|candidate\s+name|learner\s+name|"
    r"registration(?:\s+(?:number|no\.?|#))?|reg(?:istration)?\s*(?:no\.?|number|#)|"
    r"roll\s*(?:no\.?|number|#)|student\s*id|"
    r"submission\s*date|date\s+of\s+submission|submitted\s+on|date|"
    r"total\s*(?:marks?|score)|overall\s*(?:marks?|score)|marks?\s+obtained"
)


def _extract_labeled_value(text: str, labels: str) -> str | None:
    pattern = re.compile(
        rf"(?im)(?<![\w])(?:{labels})\s*[:#-]\s*"
        rf"(?P<value>[^|;,\n]*?)"
        rf"(?=\s+(?:{_METADATA_LABELS})\s*[:#-]|[|;,\n]|$)"
    )
    match = pattern.search(text)
    if match:
        value = match.group("value").strip()
        if value:
            return value

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        for width in (1, 2):
            candidate = " ".join(lines[index : index + width])
            if not re.fullmatch(rf"(?:{labels})\s*:?", candidate, re.IGNORECASE):
                continue
            value_index = index + width
            if value_index < len(lines) and lines[value_index].lower().rstrip(".") in {
                "no",
                "number",
                "date",
            }:
                value_index += 1
            if value_index < len(lines):
                return lines[value_index]
    return None


def _parse_marks_pair(value: str | None) -> dict[str, float] | None:
    if not value:
        return None
    match = re.search(
        r"(?P<awarded>\d+(?:\.\d+)?)\s*(?:/|out\s+of)\s*"
        r"(?P<maximum>\d+(?:\.\d+)?)",
        value,
        re.IGNORECASE,
    )
    if not match:
        return None
    return {
        "awarded": float(match.group("awarded")),
        "maximum": float(match.group("maximum")),
    }


def extract_submission_metadata(text: str) -> dict[str, Any]:
    student_name = _extract_labeled_value(
        text,
        r"student(?:\s+name)?|name\s+of\s+student|candidate\s+name|learner\s+name",
    )
    registration_number = _extract_labeled_value(
        text,
        r"registration(?:\s+(?:number|no\.?|#))?|"
        r"reg(?:istration)?\s*(?:no\.?|number|#)|roll\s*(?:no\.?|number|#)|student\s*id",
    )
    submission_date = _extract_labeled_value(
        text,
        r"submission\s*date|date\s+of\s+submission|submitted\s+on|date",
    )
    total_marks_text = _extract_labeled_value(
        text,
        r"total\s*(?:marks?|score)|overall\s*(?:marks?|score)|marks?\s+obtained",
    )

    question_marks: list[dict[str, Any]] = []
    seen_questions: set[str] = set()
    for line in text.splitlines():
        question_match = re.search(
            r"\b(?P<label>(?:question|q)\s*#?\s*[A-Za-z0-9.-]+)\b",
            line,
            re.IGNORECASE,
        )
        marks = _parse_marks_pair(line)
        if not question_match or not marks:
            continue
        label = re.sub(r"\s+", " ", question_match.group("label").strip())
        key = label.lower()
        if key in seen_questions:
            continue
        seen_questions.add(key)
        question_marks.append({"question": label, **marks})

    return {
        "student_name": student_name,
        "registration_number": registration_number,
        "submission_date": submission_date,
        "document_total_marks": total_marks_text,
        "document_total_score": _parse_marks_pair(total_marks_text),
        "question_marks": question_marks,
    }


_QUESTION_HEADER_PATTERN = re.compile(
    r"^\s*(?P<kind>question|q)\s*(?P<number>\d+)\s*[:.)-]\s*(?P<title>.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_RUBRIC_HEADER_PATTERN = re.compile(
    r"^\s*(?:evaluation\s+)?(?:rubric|grading\s+criteria)\b.*$",
    re.IGNORECASE | re.MULTILINE,
)
_REFERENCE_HEADER_PATTERN = re.compile(
    r"^\s*(?:reference\s+solution|model\s+answer|answer\s+key)\s*:?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_TEST_HEADER_PATTERN = re.compile(r"^\s*test\s+cases\s*:?\s*$", re.IGNORECASE | re.MULTILINE)
_STUDENT_CODE_HEADER_PATTERN = re.compile(
    r"^\s*(?:(?:student|submitted|your)\s+)?"
    r"(?:(?:submitted)\s+)?(?:answer|solution|code|program)"
    r"(?:\s*\(\s*q\s*\d+\s*\))?\s*:?\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def _rubric_text_from_table(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    criteria: list[str] = []
    for index, line in enumerate(lines[:-1]):
        if not re.fullmatch(r"\d+(?:\.\d+)?", line):
            continue
        name = lines[index + 1]
        if name.lower() in {"criterion", "expected implementation details", "max marks"}:
            continue
        criteria.append(f"{name}: {line} marks")
    return "\n".join(criteria) if criteria else text.strip()


def _extract_question_tests(text: str) -> list[dict[str, Any]]:
    tests: list[dict[str, Any]] = []
    pattern = re.compile(
        r"(?i)(visible|hidden)\s+case\s+\d+\s*:\s*(.*?)\s*(?:->|→)\s*"
        r"expected\s+output\s*:\s*(.+?)\s*$"
    )
    for line in text.splitlines():
        match = pattern.search(line)
        if not match:
            continue
        call = match.group(2).strip()
        try:
            expression = ast.parse(call, mode="eval").body
            expected = ast.literal_eval(match.group(3).strip())
        except (SyntaxError, ValueError):
            continue
        if not isinstance(expression, ast.Call):
            continue
        tests.append(
            {
                "id": f"{match.group(1).lower()}-{len(tests) + 1}",
                "call": call,
                "expected": expected,
                "hidden": match.group(1).lower() == "hidden",
            }
        )
    return tests


def extract_question_submissions(text: str) -> list[dict[str, Any]]:
    headers = list(_QUESTION_HEADER_PATTERN.finditer(text))
    questions: list[dict[str, Any]] = []
    for index, header in enumerate(headers):
        if (
            header.group("kind").lower() == "q"
            and not re.search(r"[A-Za-z]", header.group("title"))
        ):
            continue
        end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
        block = text[header.end() : end]
        rubric_match = _RUBRIC_HEADER_PATTERN.search(block)
        reference_match = _REFERENCE_HEADER_PATTERN.search(block)
        tests_match = _TEST_HEADER_PATTERN.search(block)
        student_match = _STUDENT_CODE_HEADER_PATTERN.search(block)

        if not student_match:
            continue

        prompt_end = rubric_match.start() if rubric_match else student_match.start()
        prompt = block[:prompt_end].strip()
        prompt = re.sub(r"(?im)^\s*problem\s+statement\s*:\s*", "", prompt).strip()

        rubric_end = reference_match.start() if reference_match else student_match.start()
        rubric_source = (
            block[rubric_match.end() : rubric_end].strip()
            if rubric_match
            else ""
        )
        rubric = _rubric_text_from_table(rubric_source)

        reference_end = tests_match.start() if tests_match else student_match.start()
        reference_source = (
            block[reference_match.end() : reference_end].strip()
            if reference_match
            else ""
        )
        reference_blocks = extract_code_blocks(reference_source, reference_source)
        student_source = block[student_match.end() :].strip()
        student_blocks = extract_code_blocks(student_source, student_source)
        if not student_blocks:
            continue

        tests_end = student_match.start()
        tests_source = (
            block[tests_match.end() : tests_end].strip()
            if tests_match
            else ""
        )
        question_number = header.group("number")
        questions.append(
            {
                "id": f"q{question_number}",
                "title": header.group("title").strip(),
                "question": prompt,
                "rubric": rubric,
                "student_answer": student_source,
                "code": student_blocks[0]["code"],
                "language": student_blocks[0]["language"],
                "reference_code": reference_blocks[0]["code"] if reference_blocks else None,
                "test_cases": _extract_question_tests(tests_source),
            }
        )
    return questions


def _is_watermark_style(line: dict[str, Any], span: dict[str, Any]) -> bool:
    direction = line.get("dir", (1.0, 0.0))
    rotated = abs(direction[1]) > 0.1 or direction[0] < 0.9
    oversized = span.get("size", 0) >= 18
    color = span.get("color", 0)
    light_colored = all(((color >> shift) & 0xFF) >= 0xA0 for shift in (16, 8, 0))
    return rotated or oversized or light_colored


def _page_text_without_watermarks(page: fitz.Page) -> str:
    blocks = page.get_text("dict", sort=True)["blocks"]
    entries = [
        (line, span)
        for block in blocks
        for line in block.get("lines", [])
        for span in line["spans"]
    ]
    identifier_counts = Counter(
        span["text"].strip()
        for _, span in entries
        if _WATERMARK_ID_PATTERN.fullmatch(span["text"].strip())
    )
    repeated_ids = {identifier for identifier, count in identifier_counts.items() if count > 1}

    lines: list[str] = []
    for block in blocks:
        for line in block.get("lines", []):
            line_parts: list[str] = []
            previous_span: dict[str, Any] | None = None
            for span in line["spans"]:
                text = span["text"]
                stripped_text = text.strip()
                is_repeated_identifier = stripped_text in repeated_ids or any(
                    len(stripped_text) >= 6 and identifier.startswith(stripped_text)
                    for identifier in repeated_ids
                )
                if is_repeated_identifier and _is_watermark_style(line, span):
                    continue

                if previous_span is not None:
                    gap = span["bbox"][0] - previous_span["bbox"][2]
                    space_threshold = max(
                        1.0,
                        min(span.get("size", 0), previous_span.get("size", 0)) * 0.12,
                    )
                    if (
                        gap > space_threshold
                        and not line_parts[-1].endswith((" ", "\t"))
                        and not text.startswith((" ", "\t"))
                    ):
                        line_parts.append(" ")
                line_parts.append(text)
                previous_span = span

            if line_parts:
                lines.append("".join(line_parts))
    return normalize_text("\n".join(lines))


def _dedent_code(code: str) -> str:
    lines = code.expandtabs(4).splitlines()
    nonblank_indents = [
        len(line) - len(line.lstrip())
        for line in lines
        if line.strip()
    ]
    if not nonblank_indents:
        return ""
    indent = min(nonblank_indents)
    return "\n".join(line[indent:] if line.strip() else "" for line in lines).strip()


def extract_code_blocks(text: str, answer_text: str | None) -> list[dict[str, str]]:
    blocks: list[dict[str, str]] = []
    source = answer_text if answer_text else text
    for match in _CODE_FENCE_PATTERN.finditer(source):
        code = _dedent_code(normalize_text(match.group(2)))
        if code:
            blocks.append({"language": match.group(1).strip() or "text", "code": code})

    if blocks:
        return blocks

    lines = source.splitlines()
    for index, line in enumerate(lines):
        if _CODE_LABEL_PATTERN.match(line):
            code_source = "\n".join(lines[index + 1 :])
            detected = _extract_unfenced_code_blocks(code_source)
            if detected:
                return detected
            code = _dedent_code(code_source)
            if code:
                return [{"language": _guess_language(code), "code": code}]

    if answer_text:
        detected = _extract_unfenced_code_blocks(source)
        if detected:
            return detected
        candidate = _dedent_code(answer_text)
        if candidate and _looks_like_code(candidate):
            return [{"language": _guess_language(candidate), "code": candidate}]

    return _extract_unfenced_code_blocks(source if answer_text else text)


def _looks_like_code(text: str) -> bool:
    indicators = (
        r"^\s*(?:def|class|import|from|return|if|for|while|print)\b",
        r"^\s*#include\b",
        r"^\s*(?:const|let|var|function)\b",
        r"\w+\s*\([^)]*\)\s*[{:]",
        r"^\s*\w+\s*=\s*[^=]",
    )
    return any(re.search(pattern, text, re.MULTILINE) for pattern in indicators)


def _is_code_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    return _looks_like_code(stripped) or bool(
        re.match(r"^(?:[{}()[\].,]|[+\-*/%]=|#include\b)", stripped)
        or re.search(r"(?:[+\-*/%]=|==|!=|<=|>=|->|=>|[{};])", stripped)
    )


def _guess_language(code: str) -> str:
    if re.search(r"^\s*(?:def |class |import |from |return\b|elif\b|None\b)", code, re.MULTILINE):
        return "python"
    if re.search(r"^\s*#include\b", code, re.MULTILINE):
        return "cpp"
    if re.search(r"^\s*(?:const|let|var|function)\b", code, re.MULTILINE):
        return "javascript"
    return "text"


def _extract_unfenced_code_blocks(text: str) -> list[dict[str, str]]:
    blocks: list[dict[str, str]] = []
    current_lines: list[str] = []
    for line in text.splitlines():
        if _is_code_line(line):
            current_lines.append(line)
            continue
        if not line.strip() and current_lines:
            current_lines.append("")
            continue
        if line[:1].isspace() and current_lines and line.strip():
            current_lines.append(line)
            continue
        if current_lines:
            code = _dedent_code("\n".join(current_lines))
            if code:
                blocks.append({"language": _guess_language(code), "code": code})
            current_lines = []

    if current_lines:
        code = _dedent_code("\n".join(current_lines))
        if code:
            blocks.append({"language": _guess_language(code), "code": code})
    return blocks


def parse_pdf(pdf_bytes: bytes) -> dict[str, Any]:
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
    except (fitz.FileDataError, ValueError) as error:
        raise HTTPException(status_code=422, detail="The uploaded file is not a readable PDF.") from error

    if document.is_encrypted:
        document.close()
        raise HTTPException(status_code=422, detail="Password-protected PDFs are not supported.")

    page_texts = [_page_text_without_watermarks(page) for page in document]
    page_count = len(document)
    document.close()

    raw_text = normalize_text("\n\n".join(page_texts))
    questions = extract_question_submissions(raw_text)
    sections = extract_sections(raw_text)
    if questions:
        first_question = questions[0]
        sections = {
            "question": first_question["question"],
            "rubric": first_question["rubric"],
            "answer_key": "",
            "student_answer": first_question["student_answer"],
        }
        code_blocks = [
            {
                "question_id": question["id"],
                "question_title": question["title"],
                "question_text": question["question"],
                "language": question["language"],
                "code": question["code"],
            }
            for question in questions
        ]
    else:
        answer = sections.get("student_answer", "")
        code_source = raw_text
        if not answer and sections.get("answer_key"):
            code_source = code_source.replace(sections["answer_key"], "", 1)
        code_blocks = extract_code_blocks(code_source, answer or None)
    metadata = extract_submission_metadata(raw_text)

    # Module 4: structural evidence for the grading stages. The reference
    # for similarity comes from the answer-key section when it has code.
    static_analysis = None
    if code_blocks:
        if questions:
            reference_code = questions[0]["reference_code"]
        else:
            reference_blocks = extract_code_blocks(
                raw_text, sections.get("answer_key", "")
            )
            reference_code = reference_blocks[0]["code"] if reference_blocks else None
        static_analysis = analyze_code(code_blocks[0]["code"], reference_code)

    return {
        "filename": "",
        "page_count": page_count,
        "sections": {
            "question": sections.get("question", ""),
            "rubric": sections.get("rubric", ""),
            "answer_key": sections.get("answer_key", ""),
            "student_answer": sections.get("student_answer", ""),
        },
        "submission_metadata": metadata,
        "questions": questions,
        "code_blocks": code_blocks,
        "static_analysis": static_analysis,
        "extracted_text": raw_text,
        "warnings": (
            ["No selectable text was found; this PDF may be scanned and need OCR."]
            if not raw_text
            else []
        ),
    }


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


class AnalyzeRequest(BaseModel):
    code: str
    reference_code: str | None = None


@app.post("/api/analyze")
async def analyze(request: AnalyzeRequest) -> dict[str, Any]:
    """Module 4 standalone endpoint: structural analysis of one code block."""
    return analyze_code(request.code, request.reference_code)


@app.post("/api/extract")
async def extract_pdf(file: UploadFile = File(...)) -> dict[str, Any]:
    if file.content_type != "application/pdf" and not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Upload a PDF file.")

    contents = await file.read(MAX_PDF_SIZE + 1)
    if len(contents) > MAX_PDF_SIZE:
        raise HTTPException(status_code=413, detail="PDF is too large. Maximum size is 20 MB.")
    if not contents.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="The uploaded file does not have a valid PDF signature.")

    result = parse_pdf(contents)
    result["filename"] = file.filename or "submission.pdf"
    return result


class GradeRequest(BaseModel):
    extraction: dict[str, Any]
    filename: str = ""


@app.post("/api/grade")
async def grade(request: GradeRequest) -> dict[str, Any]:
    """Run Modules 3-12 over an extraction result and persist the grade."""
    return grade_extraction(request.extraction, request.filename)


@app.post("/api/submissions")
async def create_submission(file: UploadFile = File(...)) -> dict[str, Any]:
    """Full pipeline in one call: PDF upload -> extraction -> grade."""
    extraction = await extract_pdf(file)
    grade_result = grade_extraction(extraction, extraction.get("filename", ""))
    return {"extraction": extraction, "grade": grade_result}


@app.get("/api/submissions/{submission_id}")
async def get_submission(submission_id: str) -> dict[str, Any]:
    submission = storage.get_submission(submission_id)
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found.")
    return submission


@app.get("/api/review-queue")
async def get_review_queue() -> list[dict[str, Any]]:
    return storage.review_queue()


class OverrideRequest(BaseModel):
    action: str
    corrected_score: float | None = None
    note: str = ""


@app.post("/api/review-queue/{submission_id}/override")
async def override_submission(
    submission_id: str, request: OverrideRequest
) -> dict[str, Any]:
    ok = storage.record_override(
        submission_id,
        action=request.action,
        corrected_score=request.corrected_score,
        note=request.note,
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Submission not found.")
    return {"ok": True}


@app.get("/api/analytics")
async def get_analytics() -> dict[str, Any]:
    return storage.analytics()


@app.get("/api/calibration-dataset")
async def get_calibration_dataset() -> list[dict[str, Any]]:
    """Return faculty-reviewed examples for authorized offline calibration jobs."""
    return storage.calibration_dataset()


# In production (single-service deploy) the built frontend is served by
# this same app; in local dev the Vite server handles it instead.
from pathlib import Path

from fastapi.staticfiles import StaticFiles

_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=_FRONTEND_DIST, html=True), name="frontend")
