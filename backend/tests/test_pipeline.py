"""End-to-end pipeline tests against the golden-fixture expectations."""

import os

os.environ.setdefault("GRADING_DB_PATH", "/tmp/test-grading.db")
os.environ.setdefault("GRADING_LLM_PROVIDER", "evidence")

from pipeline import grade_extraction
from rubric import parse_rubric
from sandbox import run_tests

QUESTION = (
    "Write a function calculate_total(items) that returns the sum of all "
    "prices in the list after applying a 10 percent discount to the total."
)
RUBRIC = "Correctness: 5\nLogic and structure: 3\nCode quality: 2"
ANSWER_KEY = "```python\ndef calculate_total(items):\n    if not items:\n        return 0\n    total = sum(items)\n    return total * 0.9\n```"

CORRECT = "def calculate_total(items):\n    if not items:\n        return 0\n    total = 0\n    for item in items:\n        total += item\n    return total * 0.9"
LOGIC_BUG = "def calculate_total(items):\n    total = 0\n    first = items[0]\n    for item in items:\n        total += item\n    return total * 0.9"
SYNTAX_ERROR = "def calculate_total(items)\n    total = 0\n    return total"


def extraction_for(code: str) -> dict:
    return {
        "filename": "fixture.pdf",
        "page_count": 1,
        "sections": {
            "question": QUESTION,
            "rubric": RUBRIC,
            "answer_key": ANSWER_KEY,
            "student_answer": code,
        },
        "code_blocks": [{"language": "python", "code": code}],
        "extracted_text": "",
        "warnings": [],
    }


def test_rubric_parsing():
    criteria = parse_rubric(RUBRIC)
    assert [c["max_marks"] for c in criteria] == [5.0, 3.0, 2.0]
    assert criteria[0]["id"] == "correctness"


def test_sandbox_runs_tests():
    summary = run_tests(
        CORRECT,
        [{"id": "t1", "call": "calculate_total([100, 50])", "expected": 135.0}],
        use_docker=False,
    )
    assert summary["passed"] == 1


def test_sandbox_timeout():
    summary = run_tests(
        "def calculate_total(items):\n    while True:\n        pass",
        [{"id": "t1", "call": "calculate_total([1])", "expected": 0.9}],
        timeout_s=2,
        use_docker=False,
    )
    assert summary["passed"] == 0
    assert summary["load_error"] == "timeout"


def test_pipeline_scores_ordering_matches_human_marks():
    correct = grade_extraction(extraction_for(CORRECT))
    buggy = grade_extraction(extraction_for(LOGIC_BUG))
    broken = grade_extraction(extraction_for(SYNTAX_ERROR))
    # Human marks: 10, 7, 2 — system must preserve ordering and be close.
    assert correct["total_score"] >= 9
    assert 5.5 <= buggy["total_score"] <= 8
    assert broken["total_score"] <= 2.5
    assert correct["total_score"] > buggy["total_score"] > broken["total_score"]


def test_pipeline_flags_syntax_error_for_review():
    broken = grade_extraction(extraction_for(SYNTAX_ERROR))
    assert broken["needs_faculty_review"] is True
    assert broken["test_summary"]["passed"] == 0
    assert broken["submission_id"]


def test_feedback_mentions_edge_case_for_buggy():
    buggy = grade_extraction(extraction_for(LOGIC_BUG))
    topics = [t["topic"] for t in buggy["weak_topics"]]
    assert "Edge-case handling" in topics
    assert buggy["student_feedback"]
