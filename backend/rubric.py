"""Module 3: Rubric & Reference Retrieval (simplified MVP).

Parses rubric text extracted from the PDF into structured criteria and
matches the question to a question-bank entry (test cases + topics).
The architecture's ChromaDB/embedding retrieval is deferred until the
question bank is large enough for retrieval to pay off; keyword matching
over a curated bank covers the MVP and keeps the same output contract.
"""

import json
import math
import re
from pathlib import Path
from typing import Any

from retrieval import retrieve

BANK_PATH = Path(__file__).with_name("question_bank.json")

_CRITERION_PATTERN = re.compile(
    r"^\s*(?:[-*•]\s*)?(?P<name>[A-Za-z][A-Za-z &/()'-]{1,60}?)\s*[:\-–]\s*(?P<marks>\d+(?:\.\d+)?)\s*(?:marks?)?\s*$",
    re.MULTILINE,
)

# One rubric across frontend and backend, weighted by correctness (total 10).
# Faculty can override it per assignment via the rubric section in the PDF
# or the editable rubric in the frontend.
DEFAULT_CRITERIA = [
    {"id": "correctness", "description": "Correctness (test cases passed)", "max_marks": 6.0},
    {"id": "syntax", "description": "Correct syntax", "max_marks": 1.5},
    {"id": "required_functions", "description": "Required functions used", "max_marks": 1.5},
    {"id": "whitelist_terms", "description": "Whitelist terms used, no banned terms", "max_marks": 1.0},
]


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or "criterion"


def parse_rubric(rubric_text: str) -> list[dict[str, Any]]:
    """Turn 'Correctness: 5' style lines into structured criteria."""
    criteria: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in _CRITERION_PATTERN.finditer(rubric_text or ""):
        name = match.group("name").strip()
        criterion_id = _slug(name)
        if criterion_id in seen:
            continue
        seen.add(criterion_id)
        criteria.append(
            {
                "id": criterion_id,
                "description": name,
                "max_marks": float(match.group("marks")),
            }
        )
    try:
        total = math.fsum(c["max_marks"] for c in criteria)
    except OverflowError:
        total = math.inf
    if (
        not criteria
        or not math.isfinite(total)
        or total <= 0
        or any(not math.isfinite(c["max_marks"]) or c["max_marks"] <= 0 for c in criteria)
    ):
        criteria = [dict(c) for c in DEFAULT_CRITERIA]
        total = math.fsum(c["max_marks"] for c in criteria)
    for criterion in criteria:
        criterion["weight"] = round(criterion["max_marks"] / total, 4)
    return criteria


def rubric_is_usable(rubric_text: str) -> bool:
    """Return whether the supplied rubric contains finite, positive mark values."""
    matches = list(_CRITERION_PATTERN.finditer(rubric_text or ""))
    if not matches:
        return False
    criterion_ids = [_slug(match.group("name")) for match in matches]
    if len(set(criterion_ids)) != len(criterion_ids):
        return False
    marks = [float(match.group("marks")) for match in matches]
    try:
        total = math.fsum(marks)
    except OverflowError:
        return False
    return (
        math.isfinite(total)
        and total > 0
        and all(math.isfinite(mark) and mark > 0 for mark in marks)
    )


def load_question_bank() -> list[dict[str, Any]]:
    if not BANK_PATH.exists():
        return []
    return json.loads(BANK_PATH.read_text())


def match_question(question_text: str, code: str = "") -> dict[str, Any] | None:
    """Find the best bank entry using semantic retrieval plus exact matching."""
    entries = load_question_bank()
    if not entries:
        return None
    haystack = f"{question_text}\n{code}".lower()
    best: dict[str, Any] | None = None
    best_score = 0
    for entry in entries:
        score = 0
        function_name = entry.get("function_name", "")
        if function_name and function_name.lower() in haystack:
            score += 3
        score += sum(
            1 for keyword in entry.get("keywords", []) if keyword.lower() in haystack
        )
        if score > best_score:
            best, best_score = entry, score
    if best_score > 0:
        return best
    retrieved = retrieve(haystack, entries, top_k=1)
    return retrieved[0] if retrieved and _lexical_score_for_guard(haystack, retrieved[0]) >= 0.12 else None

def _lexical_score_for_guard(query: str, entry: dict[str, Any]) -> float:
    query_words = set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_]+", query.lower()))
    content = " ".join([entry.get("title", ""), entry.get("function_name", ""), *entry.get("keywords", [])]).lower()
    return len(query_words & set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_]+", content))) / max(1, len(set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_]+", content))))


def suggest_topics(
    weak_topics: list[str], bank_entry: dict[str, Any] | None
) -> list[dict[str, str]]:
    """Map weak topics to curated practice suggestions with stable metadata."""
    suggestions: list[dict[str, str]] = []
    bank_topics = (bank_entry or {}).get("topics", {})
    for topic in weak_topics:
        suggestion = bank_topics.get(topic) or f"Practice: targeted exercises on {topic.lower()}"
        suggestions.append({"topic": topic, "suggestion": suggestion, "source": "question_bank"})
    return suggestions
