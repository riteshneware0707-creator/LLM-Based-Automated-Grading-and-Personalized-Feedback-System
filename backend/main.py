import ast
import io
import json
import logging
import math
import re
import traceback
import unicodedata
import zipfile
import os
from collections import Counter
from typing import Any

import pymupdf as fitz
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from languages import detect_language, normalize_language
from sandbox import SandboxUnavailableError
import storage
from pipeline import SubmissionValidationError, grade_extraction
from static_analysis import analyze_code

app = FastAPI(title="Automated Grading — PDF Ingestion", version="0.1.0")
logger = logging.getLogger("uvicorn.error")


@app.exception_handler(Exception)
async def unexpected_error(_request: Request, error: Exception) -> JSONResponse:
    """Keep API failures JSON-shaped and record the real server-side cause."""
    logger.error("Unhandled grading request failure: %s\n%s", error, traceback.format_exc())
    return JSONResponse(
        status_code=500,
        content={
            "detail": "The grading service failed while processing this PDF.",
            "error_type": type(error).__name__,
        },
    )


@app.exception_handler(SandboxUnavailableError)
async def sandbox_unavailable(
    _request: Request, error: SandboxUnavailableError
) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(error)})


app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted({
        origin.strip()
        for origin in (
            os.getenv("GRADING_CORS_ORIGINS", "")
            + ",http://localhost:5173,https://frontend-zeta-blond-j281u8bbel.vercel.app"
        ).split(",")
        if origin.strip()
    }),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

MAX_PDF_SIZE = 20 * 1024 * 1024
MAX_BATCH_ARCHIVE_SIZE = 100 * 1024 * 1024
MAX_BATCH_FILES = 200
REGISTRATION_NUMBER = re.compile(r"^(?P<year>\d{2})(?P<branch>[A-Za-z]{3})(?P<number>\d{4})\.pdf$", re.IGNORECASE)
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
        expected_text = match.group(3).strip()
        try:
            expression = ast.parse(call, mode="eval").body
            if not isinstance(expression, ast.Call):
                continue
        except SyntaxError:
            # C/C++/Java calls such as Solution.add(2, 3) or new
            # Solution().add(2, 3) are not Python expressions.
            if not re.fullmatch(
                r"(?:new\s+)?[\w.]+(?:\s*\(\s*\))?(?:\s*\.\s*\w+)?\s*\(.*\)",
                call,
                re.DOTALL,
            ):
                continue
        try:
            expected = ast.literal_eval(expected_text)
        except (SyntaxError, ValueError):
            # JSON/C-family literals: true/false/null and quoted strings.
            lowered = expected_text.lower()
            if lowered in {"true", "false"}:
                expected = lowered == "true"
            elif lowered in {"null", "none", "nullptr"}:
                expected = None
            elif re.fullmatch(r"-?\d+(?:\.\d+)?", expected_text):
                expected = float(expected_text) if "." in expected_text else int(expected_text)
            elif len(expected_text) >= 2 and expected_text[0] == expected_text[-1] and expected_text[0] in "\"'":
                expected = expected_text[1:-1]
            else:
                expected = expected_text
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
            tag = match.group(1).strip().lower()
            tagged_language = normalize_language(tag)
            detected_language = detect_language(code)
            # PDFs can contain stale ```python labels. Strong Java/C/C++
            # markers must win over a contradictory Python tag.
            if tagged_language == "python" and detected_language in {"c", "cpp", "java"}:
                language = detected_language
            else:
                language = tagged_language or (
                    detected_language if tag in {"", "text"} else tag
                )
            blocks.append({"language": language, "code": code})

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


# Line shapes shared by the supported languages (Python, C, C++, Java).
# Used to pull unfenced code out of PDF text without swallowing prose:
# every pattern needs a code-only marker (braces, semicolons, a keyword
# declaration, a preprocessor line, ...), not just English words.
_CODE_LINE_PATTERNS = (
    # Comments (all supported languages)
    r"^(?://|/\*|\*|#).*$",
    # Python
    r"^(?:def|class|import|from|return|if|elif|else|for|while|print|try|except|finally|with|lambda|pass|raise|yield|assert|del|global|nonlocal)\b.*[:=(\[]?\s*$",
    r"^(?:def|class)\s+\w+.*:\s*$",
    r"^(?:if|elif|for|while|else|try|except|finally|with)\b.*:\s*$",
    r"^[\w.\[\]]+\s*(?:[+\-*/%&|^]=|=)\s*\S.*$",
    r"^[\w.]+\s*\(.*\)\s*$",
    # Preprocessor / includes / Java package & imports / C++ using
    r"^#\s*(?:include|define|ifdef|ifndef|endif|pragma)\b",
    r"^(?:package|import)\s+[\w.*]+\s*;$",
    r"^using\s+(?:namespace\s+)?[\w:]+\s*;$",
    # Type / class / function declarations (C, C++, Java)
    r"^(?:public|private|protected|static|final|abstract|virtual|inline|const|constexpr|unsigned|signed|long|short|volatile|extern|synchronized|native|transient|friend|explicit|override|noexcept)\b.*[;{]\s*$",
    r"^(?:class|struct|union|enum|interface|namespace|template)\b.*[{;]?\s*$",
    r"^(?:void|int|double|float|char|bool|boolean|byte|short|long|String|auto|size_t|uint\w*|int\w+_t|vector|map|set|pair|queue|stack|unordered_map|unordered_set|list|deque)\b[\w\s*&<>\[\],:]*[=;({]",
    r"^[\w:.\[\]]+\s*(?:<<|>>).+;\s*$",
    r"^(?:[\w:*&<>]+\s+)+[A-Za-z_]\w*\s*\([^;{}]*\)\s*(?:const\s*)?[{;]?\s*$",
    r"^(?:public|private|protected)\s*:\s*$",
    r"^@\w+(?:\([^)]*\))?\s*$",
    # Statements
    r"^(?:return|break|continue|throw|throws|goto)\b.*;\s*$",
    r"^(?:if|else\s+if|for|while|do|switch|catch)\s*\(.*\)\s*\{?\s*$",
    r"^else\s*\{?\s*$",
    r"^(?:case\s+.+|default)\s*:\s*$",
    r"^(?:System\s*\.\s*out|printf|scanf|fprintf|sprintf|puts|cout|cin|cerr|print|println)\b.*;\s*$",
    r"^[\w.\[\]]+\s*(?:\+\+|--|[+\-*/%&|^]?=|<<|>>)\s*.+;\s*$",
    r"^(?:[\w.]+\s*)?(?:\+\+|--)\s*[\w.\[\]]+\s*;\s*$",
    r"^[\w.]+\s*\([^;{}]*\)\s*;\s*$",
    r"^\w+(?:\s*\[[^\]]*\])?\s+\w+(?:\s*\[[^\]]*\])?\s*(?:=[^;]*)?;\s*$",
    # Closers / continuations
    r"^[{}()[\].,;]+$",
    r"^\}\s*(?:else|while|catch|finally)\b.*$",
    r"^[+\-*/%<>=!&|?:.,].*",
)


def _looks_like_code(text: str) -> bool:
    if detect_language(text) != "text":
        return True
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return False
    code_lines = sum(
        1
        for line in lines
        if any(re.match(pattern, line) for pattern in _CODE_LINE_PATTERNS)
    )
    # A block is code when most of it is code-shaped; a lone English
    # sentence mentioning e.g. "return" must not qualify.
    return code_lines >= max(1, (len(lines) + 1) // 2)


def _is_code_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    return any(re.match(pattern, stripped) for pattern in _CODE_LINE_PATTERNS)


def _guess_language(code: str) -> str:
    return detect_language(code)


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
    first_code_block = next(
        (block for block in code_blocks if block.get("code", "").strip()),
        None,
    )

    # Module 4: structural evidence for the grading stages. The reference
    # for similarity comes from the answer-key section when it has code.
    static_analysis = None
    if first_code_block:
        if questions:
            matching_question = next(
                (
                    question
                    for question in questions
                    if question["id"] == first_code_block.get("question_id")
                ),
                {},
            )
            reference_code = matching_question.get("reference_code")
        else:
            reference_blocks = extract_code_blocks(
                raw_text, sections.get("answer_key", "")
            )
            reference_code = reference_blocks[0]["code"] if reference_blocks else None
        static_analysis = analyze_code(
            first_code_block["code"],
            reference_code,
            language=first_code_block.get("language"),
        )

    warnings = []
    if not raw_text:
        warnings.append(
            "No selectable text was found; this PDF may be scanned and need OCR."
        )
    if not first_code_block:
        warnings.append(
            "No code was extracted; verify the submission and review its grade manually."
        )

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
        "warnings": warnings,
    }


@app.get("/api/health")
async def health() -> dict[str, str]:
    # version marker: proves which backend build is actually deployed
    return {"status": "ok", "version": "multi-question-questions-array"}


class AnalyzeRequest(BaseModel):
    code: str
    reference_code: str | None = None
    language: str | None = None


@app.post("/api/analyze")
async def analyze(request: AnalyzeRequest) -> dict[str, Any]:
    """Module 4 standalone endpoint: structural analysis of one code block."""
    return analyze_code(request.code, request.reference_code, language=request.language)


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


def _validate_grade_extraction(extraction: dict[str, Any]) -> None:
    sections = extraction.get("sections", {})
    if not isinstance(sections, dict) or any(
        key in sections and not isinstance(sections[key], str)
        for key in ("question", "rubric", "answer_key", "student_answer")
    ):
        raise HTTPException(
            status_code=422,
            detail="Extraction sections must contain text values.",
        )

    code_blocks = extraction.get("code_blocks", [])
    if code_blocks is None:
        code_blocks = []
    if not isinstance(code_blocks, list) or any(
        not isinstance(block, dict)
        or not isinstance(block.get("code"), str)
        or (
            block.get("language") is not None
            and not isinstance(block.get("language"), str)
        )
        for block in code_blocks
    ):
        raise HTTPException(
            status_code=422,
            detail="Each extracted code block must contain code text and an optional language.",
        )

    questions = extraction.get("questions", [])
    if questions is None:
        questions = []
    if not isinstance(questions, list):
        raise HTTPException(status_code=422, detail="Questions must be a list.")
    for question in questions:
        if not isinstance(question, dict) or any(
            not isinstance(question.get(key), str)
            for key in (
                "id",
                "title",
                "question",
                "rubric",
                "student_answer",
                "code",
            )
        ):
            raise HTTPException(
                status_code=422,
                detail="Each extracted question must contain its text and code fields.",
            )
        test_cases = question.get("test_cases", [])
        if not isinstance(test_cases, list):
            raise HTTPException(
                status_code=422,
                detail="Question test_cases must be a list.",
            )
        test_ids = set()
        for test_case in test_cases:
            if (
                not isinstance(test_case, dict)
                or not isinstance(test_case.get("id"), str)
                or not test_case["id"].strip()
                or (
                    test_case.get("call") is not None
                    and not isinstance(test_case.get("call"), str)
                )
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Each question test case must have a unique ID and optional call text.",
                )
            if test_case["id"] in test_ids:
                raise HTTPException(
                    status_code=422,
                    detail="Question test case IDs must be unique.",
                )
            test_ids.add(test_case["id"])
        if (
            question.get("language") is not None
            and not isinstance(question.get("language"), str)
        ) or (
            question.get("reference_code") is not None
            and not isinstance(question.get("reference_code"), str)
        ):
            raise HTTPException(
                status_code=422,
                detail="Question language or reference_code has an invalid shape.",
            )

    static_analysis = extraction.get("static_analysis")
    if static_analysis is not None and not isinstance(static_analysis, dict):
        raise HTTPException(
            status_code=422,
            detail="Static analysis must be an object or null.",
        )


@app.post("/api/grade")
async def grade(request: GradeRequest) -> dict[str, Any]:
    """Run Modules 3-12 over an extraction result and persist the grade."""
    _validate_grade_extraction(request.extraction)
    try:
        return grade_extraction(request.extraction, request.filename)
    except SubmissionValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/submissions")
async def create_submission(file: UploadFile = File(...)) -> dict[str, Any]:
    """Full pipeline in one call: PDF upload -> extraction -> grade."""
    extraction = await extract_pdf(file)
    try:
        grade_result = grade_extraction(
            extraction, extraction.get("filename", "")
        )
    except SubmissionValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"extraction": extraction, "grade": grade_result}


def _batch_student(filename: str, extraction: dict[str, Any], grade: dict[str, Any]) -> dict[str, Any]:
    """Translate the normal grading result into the teacher dashboard contract."""
    match = REGISTRATION_NUMBER.match(filename)
    regno = filename[:-4].upper()
    extracted_name = (extraction.get("submission_metadata") or {}).get("student_name")
    name_match = re.search(
        r"(?im)^\s*(?:student|name)\s*:\s*(.+?)(?=\s+\|\s+|$)",
        extraction.get("extracted_text", ""),
    )
    student_name = (
        extracted_name
        or (name_match.group(1).strip() if name_match else None)
        or (f"Student {match.group('number')}" if match else regno)
    )
    test_summary = grade.get("test_summary") or {}
    analysis = grade.get("static_analysis") or {}
    code_blocks = extraction.get("code_blocks") or []
    code_block = next(
        (
            block
            for block in code_blocks
            if isinstance(block, dict)
            and isinstance(block.get("code"), str)
            and block["code"].strip()
        ),
        {},
    )
    code = code_block.get("code", "")
    # Per-question detail for multi-question submissions: the View work
    # page must show every question (prompt, code, marks, tests), not
    # just the first code block. Merge extraction questions with their
    # graded results by position.
    extracted_questions = extraction.get("questions") or []
    graded_questions = grade.get("question_results") or []
    questions = []
    for index, question in enumerate(extracted_questions):
        result = graded_questions[index] if index < len(graded_questions) else {}
        q_tests = result.get("test_summary") or {}
        questions.append({
            "id": question.get("id") or f"q{index + 1}",
            "label": result.get("question_label") or f"Q{index + 1}",
            "title": question.get("title") or result.get("question_title") or "",
            "prompt": question.get("question", ""),
            "code": question.get("code", ""),
            "language": question.get("language") or grade.get("language"),
            "marks": result.get("total_score"),
            "maxMarks": result.get("max_score"),
            "feedback": result.get("student_feedback", ""),
            "testsPassed": q_tests.get("passed", 0),
            "testsTotal": q_tests.get("total", 0),
            "testResults": q_tests.get("results", []),
            "testCases": result.get("test_cases", []),
            "requiredFunction": result.get("required_function"),
            "bannedTerms": (result.get("static_analysis") or {}).get("banned_terms", []),
            "rubricBreakdown": result.get("criterion_evaluations", []),
            "evaluator_provider": result.get(
                "evaluator_provider", grade.get("evaluator_provider")
            ),
            "evaluator_model": result.get(
                "evaluator_model", grade.get("evaluator_model")
            ),
        })
    input_tokens = max(1, len(extraction.get("extracted_text", "")) // 4)
    output_tokens = max(1, len(grade.get("student_feedback", "")) // 4)
    status = "Needs review" if grade.get("needs_faculty_review") else "LLM graded"
    return {
        "regno": regno,
        "name": student_name,
        "status": "Teacher marked" if grade.get("teacher_marks") is not None else status,
        "llmMarks": grade.get("total_score", 0),
        "maxMarks": grade.get("max_score", 10),
        "evaluator": grade.get("evaluator"),
        "evaluator_provider": grade.get("evaluator_provider"),
        "evaluator_model": grade.get("evaluator_model"),
        "teacherMarks": grade.get("teacher_marks"),
        "teacherQuestionMarks": grade.get("teacher_question_marks", {}),
        "feedback": grade.get("student_feedback", ""),
        "reviewComment": grade.get("teacher_review_comment", ""),
        "tokens": {"input": input_tokens, "output": output_tokens},
        "correctness": {
            "testsPassed": test_summary.get("passed", 0),
            "testsTotal": test_summary.get("total", 0),
            "syntaxOk": analysis.get("syntax_ok", True),
            "functionsUsed": len(analysis.get("functions", [])),
            "functionsRequired": 1,
            "whitelistOk": not bool(analysis.get("banned_terms", [])),
        },
        "testResults": test_summary.get("results", []),
        "testCases": grade.get("test_cases", []),
        "problem": {
            "id": grade.get("question_id"),
            "title": (
                grade.get("question_title")
                or (extracted_questions[0].get("title") if extracted_questions else "")
            ),
            "description": (
                extracted_questions[0].get("question")
                if extracted_questions
                else (extraction.get("sections") or {}).get("question", "")
            ),
            "requiredFunction": grade.get("required_function"),
            "bannedTerms": analysis.get("banned_terms", []),
        },
        "rubricBreakdown": grade.get("criterion_evaluations", []),
        "submission": {
            "fileName": filename,
            "language": grade.get("language") or "Unknown",
            "code": code,
        },
        "questions": questions,
        "grade": grade,
    }


@app.post("/api/batch-submissions")
async def create_batch_submission(
    file: UploadFile = File(...),
    rubric: str = Form(""),
    rubric_text: str = Form(""),
    rubric_file: UploadFile | None = File(None),
) -> dict[str, Any]:
    """Grade every PDF in one ZIP against the teacher-provided rubric.

    Rubric precedence: teacher's rubric file/text supplied with this upload,
    then a rubric section inside each submission PDF, then the default rubric.
    The website does not define the rubric; the teacher provides it.
    """
    filename = (file.filename or "").lower()
    if not filename.endswith(".zip"):
        raise HTTPException(status_code=415, detail="Upload a ZIP file.")
    archive_bytes = await file.read(MAX_BATCH_ARCHIVE_SIZE + 1)
    if len(archive_bytes) > MAX_BATCH_ARCHIVE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="ZIP archive is too large. Maximum size is 100 MiB.",
        )
    try:
        archive = zipfile.ZipFile(io.BytesIO(archive_bytes))
    except zipfile.BadZipFile as error:
        raise HTTPException(status_code=422, detail="The uploaded file is not a readable ZIP archive.") from error

    entries = [
        info for info in archive.infolist()
        if not info.is_dir() and info.filename.lower().endswith(".pdf")
    ]
    if not entries:
        raise HTTPException(status_code=422, detail="The ZIP must contain at least one PDF submission.")
    if len(entries) > MAX_BATCH_FILES:
        raise HTTPException(status_code=413, detail=f"A batch may contain at most {MAX_BATCH_FILES} PDFs.")

    registration_numbers = []
    invalid_names = []
    for info in entries:
        student_filename = info.filename.split("/")[-1]
        if REGISTRATION_NUMBER.match(student_filename):
            registration_numbers.append(student_filename[:-4].upper())
        else:
            invalid_names.append(info.filename)
    if invalid_names:
        raise HTTPException(
            status_code=422,
            detail="Each PDF must be named like 25BCE2341.pdf. Invalid files: " + ", ".join(invalid_names[:5]),
        )
    duplicate_regnos = sorted(
        regno for regno, count in Counter(registration_numbers).items() if count > 1
    )
    if duplicate_regnos:
        raise HTTPException(
            status_code=422,
            detail="Each student may have only one PDF in a batch. Duplicate registration numbers: "
            + ", ".join(duplicate_regnos[:5]),
        )

    teacher_rubric = (rubric_text or "").strip()
    if rubric_file is not None and rubric_file.filename:
        raw = await rubric_file.read(MAX_PDF_SIZE + 1)
        if len(raw) > MAX_PDF_SIZE:
            raise HTTPException(
                status_code=413,
                detail="Rubric file is too large. Maximum size is 20 MiB.",
            )
        if rubric_file.filename.lower().endswith(".pdf"):
            teacher_rubric = parse_pdf(raw).get("extracted_text", "").strip()
        else:
            teacher_rubric = raw.decode("utf-8", errors="replace").strip()
    if not teacher_rubric and rubric:
        # Backwards compat: JSON list of {label, max} criteria.
        try:
            rubric_rows = json.loads(rubric)
        except json.JSONDecodeError as error:
            raise HTTPException(status_code=422, detail="The rubric payload is invalid JSON.") from error
        if not isinstance(rubric_rows, list):
            raise HTTPException(status_code=422, detail="The rubric payload must be a list of criteria.")
        if not rubric_rows:
            raise HTTPException(
                status_code=422,
                detail="The rubric payload must include at least one criterion.",
            )
        lines = []
        for row in rubric_rows:
            if not isinstance(row, dict):
                raise HTTPException(
                    status_code=422,
                    detail="Each rubric criterion must be an object.",
                )
            label = row.get("description") or row.get("label") or row.get("id") or row.get("key") or "Criterion"
            if not isinstance(label, str) or not label.strip():
                raise HTTPException(
                    status_code=422,
                    detail="Each rubric criterion must have a text label.",
                )
            raw_max_marks = row.get("max", row.get("max_marks"))
            if isinstance(raw_max_marks, bool) or not isinstance(
                raw_max_marks, (int, float)
            ):
                raise HTTPException(status_code=422, detail=f"Rubric mark for '{label}' must be a number.")
            try:
                max_marks = float(raw_max_marks)
            except OverflowError as error:
                raise HTTPException(
                    status_code=422,
                    detail=f"Rubric mark for '{label}' must be a finite positive number.",
                ) from error
            if not math.isfinite(max_marks) or max_marks <= 0:
                raise HTTPException(
                    status_code=422,
                    detail=f"Rubric mark for '{label}' must be a finite positive number.",
                )
            lines.append(f"{label}: {max_marks}")
        teacher_rubric = "\n".join(lines)

    students = []
    errors = []
    for info in entries:
        short_name = info.filename.split("/")[-1]
        try:
            if info.file_size > MAX_PDF_SIZE:
                raise HTTPException(
                    status_code=413,
                    detail="PDF is too large. Maximum size is 20 MB.",
                )
            with archive.open(info) as pdf_file:
                pdf_bytes = pdf_file.read(MAX_PDF_SIZE + 1)
            if len(pdf_bytes) > MAX_PDF_SIZE or not pdf_bytes.startswith(b"%PDF-"):
                raise HTTPException(status_code=422, detail="PDF is too large or has an invalid PDF signature.")
            extraction = parse_pdf(pdf_bytes)
            extraction["filename"] = short_name
            if teacher_rubric:
                extraction.setdefault("sections", {})["rubric"] = teacher_rubric
            grade_result = grade_extraction(extraction, short_name, teacher_rubric=teacher_rubric)
            student = _batch_student(short_name, extraction, grade_result)
            students.append(student)
            # Persist so the student can fetch their result by regno
            # from their own computer (end-to-end flow).
            storage.save_batch_student(student)
        except HTTPException as error:
            errors.append({"filename": short_name, "error": error.detail})
        except SubmissionValidationError as error:
            errors.append({"filename": short_name, "error": str(error)})
        except Exception as error:
            logger.exception("Batch grading failed for %s", short_name)
            errors.append({"filename": short_name, "error": f"{type(error).__name__}: {error}"})

    if not students:
        raise HTTPException(status_code=422, detail={"message": "No PDFs could be graded.", "errors": errors})
    return {"students": students, "errors": errors, "count": len(students)}


@app.get("/api/students/{regno}")
async def get_student_result(regno: str) -> dict[str, Any]:
    """Student self-lookup: latest graded result for a registration number."""
    normalized_regno = regno.strip().upper()
    student = storage.get_batch_student(normalized_regno)
    if not student:
        submission = storage.get_submission_by_registration_number(normalized_regno)
        if submission:
            student = _batch_student(
                submission["filename"],
                submission["extraction"],
                submission["grade"],
            )
            student["regno"] = normalized_regno
    if not student:
        raise HTTPException(
            status_code=404,
            detail=f"No evaluated submission found for {normalized_regno} yet. "
                   "Ask your faculty if the batch has been graded.",
        )
    return {"student": student}


class TeacherMarkingRequest(BaseModel):
    teacherMarks: float
    teacherQuestionMarks: dict[str, float] = {}
    reviewComment: str = ""


@app.post("/api/students/{regno}/teacher-marking")
async def save_teacher_marking(regno: str, request: TeacherMarkingRequest) -> dict[str, Any]:
    """Persist teacher marking so the student sees it on lookup."""
    student = storage.save_teacher_marking(
        regno.strip().upper(),
        teacher_marks=request.teacherMarks,
        teacher_question_marks=request.teacherQuestionMarks,
        review_comment=request.reviewComment,
    )
    if student is None:
        raise HTTPException(status_code=404, detail="Student result not found. Grade the batch first.")
    return {"student": student}


class SingleSubmissionTeacherMarkingRequest(BaseModel):
    teacherMarks: float = Field(ge=0, allow_inf_nan=False)
    reviewComment: str = ""


@app.post("/api/submissions/{submission_id}/teacher-marking")
async def save_single_submission_teacher_marking(
    submission_id: str, request: SingleSubmissionTeacherMarkingRequest
) -> dict[str, Any]:
    """Persist teacher marking for an individually uploaded submission."""
    submission = storage.get_submission(submission_id)
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found.")

    grade = submission["grade"]
    if request.teacherMarks > grade["max_score"]:
        raise HTTPException(
            status_code=422,
            detail=f"Teacher marks cannot exceed {grade['max_score']}.",
        )
    if (
        request.teacherMarks != grade["total_score"]
        and not request.reviewComment.strip()
    ):
        raise HTTPException(
            status_code=422,
            detail="Add a comment explaining why the marks were changed.",
        )

    updated = storage.save_submission_teacher_marking(
        submission_id,
        teacher_marks=request.teacherMarks,
        review_comment=request.reviewComment.strip(),
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Submission not found.")
    if updated.get("registration_number"):
        student = _batch_student(
            updated["filename"], updated["extraction"], updated["grade"]
        )
        student["regno"] = updated["registration_number"]
        storage.save_batch_student(student)
    return {"submission": updated}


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


# In production (single-service deploy) the built frontend is served by
# this same app; in local dev the Vite server handles it instead.
from pathlib import Path

from fastapi.staticfiles import StaticFiles

_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=_FRONTEND_DIST, html=True), name="frontend")
