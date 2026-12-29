"""End-to-end pipeline tests against the golden-fixture expectations."""

import math
import os

import pytest
import pymupdf as fitz

os.environ.setdefault("GRADING_DB_PATH", "/tmp/test-grading.db")
os.environ.setdefault("GRADING_LLM_PROVIDER", "evidence")

from pipeline import SubmissionValidationError, grade_extraction
import pipeline
from main import _batch_student, parse_pdf
from rubric import parse_rubric
from sandbox import SandboxUnavailableError, run_tests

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


@pytest.mark.parametrize(
    "rubric_text",
    ["Correctness: 0", "Correctness: 1e309", "no structured rubric marks"],
)
def test_invalid_rubrics_use_finite_defaults(rubric_text):
    criteria = parse_rubric(rubric_text)

    assert [criterion["id"] for criterion in criteria] == [
        "correctness",
        "syntax",
        "required_functions",
        "whitelist_terms",
    ]
    assert all(
        math.isfinite(criterion["max_marks"]) and criterion["max_marks"] > 0
        for criterion in criteria
    )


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


def test_required_docker_fails_closed_even_when_fallback_is_requested(monkeypatch):
    monkeypatch.setenv("GRADING_REQUIRE_DOCKER", "true")
    monkeypatch.setattr("sandbox.docker_available", lambda: False)

    with pytest.raises(SandboxUnavailableError, match="Docker is required"):
        run_tests(
            CORRECT,
            [{"id": "t1", "call": "calculate_total([100, 50])", "expected": 135.0}],
            use_docker=False,
        )


def test_required_docker_uses_docker_when_available(monkeypatch):
    monkeypatch.setenv("GRADING_REQUIRE_DOCKER", "true")
    monkeypatch.setattr("sandbox.docker_available", lambda: True)
    monkeypatch.setattr(
        "sandbox._run_docker",
        lambda code, tests, timeout_s: {
            "payload": {
                "load_error": None,
                "results": [{"id": "t1", "value": 135.0, "error": None}],
            },
            "elapsed_ms": 1,
            "timed_out": False,
        },
    )

    def fail_if_subprocess_is_used(*args):
        raise AssertionError("subprocess fallback used")

    monkeypatch.setattr("sandbox._run_subprocess", fail_if_subprocess_is_used)

    summary = run_tests(
        CORRECT,
        [{"id": "t1", "call": "calculate_total([100, 50])", "expected": 135.0}],
        use_docker=False,
    )

    assert summary["runner"] == "docker"
    assert summary["passed"] == 1


def test_pipeline_scores_ordering_matches_human_marks(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")
    correct = grade_extraction(extraction_for(CORRECT))
    buggy = grade_extraction(extraction_for(LOGIC_BUG))
    broken = grade_extraction(extraction_for(SYNTAX_ERROR))
    # Human marks: 10, 7, 2 — system must preserve ordering and be close.
    assert correct["total_score"] >= 9
    assert 5.5 <= buggy["total_score"] <= 8
    assert broken["total_score"] <= 2.5
    assert correct["total_score"] > buggy["total_score"] > broken["total_score"]


def test_pipeline_flags_syntax_error_for_review(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")
    broken = grade_extraction(extraction_for(SYNTAX_ERROR))
    assert broken["needs_faculty_review"] is True
    assert broken["test_summary"]["passed"] == 0
    assert broken["submission_id"]


def test_pipeline_rejects_code_free_work_before_grading(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")
    monkeypatch.setenv("GRADING_LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def fail_if_tests_run(*args, **kwargs):
        raise AssertionError("Tests must not run when no code was extracted")

    monkeypatch.setattr(pipeline, "run_tests", fail_if_tests_run)
    monkeypatch.setattr(
        pipeline.storage,
        "save_submission",
        lambda **kwargs: pytest.fail("A rejected upload must not be persisted"),
    )
    extraction = extraction_for("")
    extraction["sections"]["student_answer"] = (
        "The algorithm should add both values."
    )

    with pytest.raises(
        SubmissionValidationError, match="No code block was found"
    ) as error:
        grade_extraction(extraction)

    assert "No grade was created" in str(error.value)


def test_blank_pdf_is_rejected_before_grading(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")
    monkeypatch.setenv("GRADING_LLM_PROVIDER", "evidence")
    monkeypatch.setattr(
        pipeline.storage,
        "save_submission",
        lambda **kwargs: pytest.fail("A rejected upload must not be persisted"),
    )
    document = fitz.open()
    document.new_page()
    pdf_bytes = document.tobytes()
    document.close()
    extraction = parse_pdf(pdf_bytes)

    assert any("No code was extracted" in warning for warning in extraction["warnings"])
    with pytest.raises(
        SubmissionValidationError, match="No code block was found"
    ):
        grade_extraction(extraction, "blank.pdf")


def test_pipeline_uses_evidence_fallback_for_invalid_llm_results(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")
    monkeypatch.setattr(
        pipeline,
        "run_tests",
        lambda code, test_cases, language=None: {
            "passed": len(test_cases),
            "total": len(test_cases),
            "pass_rate": 1.0 if test_cases else None,
            "first_failure": None,
            "results": [],
            "runner": "test",
            "load_error": None,
            "language": language,
        },
    )

    class InvalidLLMEvaluator:
        name = "llm"
        provider = "gemini"
        model_name = "mock"

        def evaluate(self, **kwargs):
            raise ValueError("duplicate criterion result")

    monkeypatch.setattr(
        pipeline, "get_evaluator", lambda: InvalidLLMEvaluator()
    )

    grade = grade_extraction(extraction_for(CORRECT))

    assert grade["evaluator"] == "evidence (LLM fallback)"
    assert grade["evaluator_provider"] == "evidence"
    assert all(
        0 <= item["marks_awarded"] <= item["max_marks"]
        for item in grade["criterion_evaluations"]
    )


def test_unparseable_rubric_uses_defaults_but_requires_review(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")
    monkeypatch.setenv("GRADING_LLM_PROVIDER", "evidence")
    monkeypatch.setattr(
        pipeline,
        "run_tests",
        lambda code, test_cases, language=None: {
            "passed": len(test_cases),
            "total": len(test_cases),
            "pass_rate": 1.0 if test_cases else None,
            "first_failure": None,
            "results": [],
            "runner": "test",
            "load_error": None,
            "language": language,
        },
    )
    extraction = extraction_for(CORRECT)
    extraction["sections"]["rubric"] = "Correctness: many marks"

    grade = grade_extraction(extraction)

    assert grade["max_score"] == 10
    assert grade["needs_faculty_review"] is True
    assert any("default criteria were used" in reason for reason in grade["confidence_reasons"])


def test_code_without_assignment_context_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")
    monkeypatch.setenv("GRADING_LLM_PROVIDER", "evidence")
    extraction = extraction_for(CORRECT)
    extraction["sections"]["question"] = ""
    extraction["sections"]["rubric"] = ""

    with pytest.raises(
        SubmissionValidationError, match="no assignment question or rubric"
    ):
        grade_extraction(extraction)


def test_feedback_mentions_edge_case_for_buggy(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")
    buggy = grade_extraction(extraction_for(LOGIC_BUG))
    topics = [t["topic"] for t in buggy["weak_topics"]]
    assert "Edge-case handling" in topics
    assert buggy["student_feedback"]


def test_batch_student_includes_submission_tests_without_hidden_inputs(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")
    extraction = extraction_for(CORRECT)
    grade = grade_extraction(extraction)

    student = _batch_student("25BCE1234.pdf", extraction, grade)

    assert student["evaluator_provider"] == grade["evaluator_provider"]
    assert student["evaluator_model"] == grade["evaluator_model"]
    assert student["problem"]["title"] == "Calculate total with discount"
    assert student["problem"]["description"] == QUESTION
    assert student["problem"]["requiredFunction"] == "calculate_total"
    assert student["testCases"][0]["call"] == "calculate_total([100, 50])"
    hidden_case = next(case for case in student["testCases"] if case["hidden"])
    assert "call" not in hidden_case
    assert "expected" not in hidden_case


def test_batch_student_displays_the_code_block_that_was_graded():
    extraction = extraction_for("")
    extraction["code_blocks"] = [
        {"language": "python", "code": "   "},
        {"language": "python", "code": CORRECT},
    ]

    student = _batch_student(
        "25BCE1234.pdf",
        extraction,
        {"test_summary": {}, "static_analysis": {}},
    )

    assert student["submission"]["code"] == CORRECT


def test_pipeline_grades_each_question_and_combines_scores(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline.storage, "DB_PATH", tmp_path / "grading.db")

    def fake_run_tests(code, test_cases, language=None):
        return {
            "passed": len(test_cases),
            "total": len(test_cases),
            "pass_rate": 1.0,
            "first_failure": None,
            "results": [
                {
                    "id": test["id"],
                    "passed": True,
                    "hidden": test.get("hidden", False),
                    "error": None,
                    "expected": test["expected"],
                    "actual": test["expected"],
                }
                for test in test_cases
            ],
            "runner": "test",
            "load_error": None,
        }

    monkeypatch.setattr(pipeline, "run_tests", fake_run_tests)
    extraction = extraction_for(CORRECT)
    extraction["questions"] = [
        {
            "id": "q1",
            "title": "Calculate total",
            "question": QUESTION,
            "rubric": RUBRIC,
            "student_answer": CORRECT,
            "code": CORRECT,
            "language": "python",
            "reference_code": None,
            "test_cases": [
                {"id": "case-1", "call": "calculate_total([100])", "expected": 90}
            ],
        },
        {
            "id": "q2",
            "title": "Calculate total again",
            "question": QUESTION,
            "rubric": RUBRIC,
            "student_answer": CORRECT,
            "code": CORRECT,
            "language": "python",
            "reference_code": None,
            "test_cases": [
                {"id": "case-1", "call": "calculate_total([50])", "expected": 45}
            ],
        },
    ]

    grade = grade_extraction(extraction)

    assert [result["question_label"] for result in grade["question_results"]] == [
        "q1",
        "q2",
    ]
    assert grade["total_score"] == 20
    assert grade["max_score"] == 20
    assert grade["test_summary"]["passed"] == 2
    assert grade["submission_id"]
    assert grade["evaluator_provider"] == "evidence"
    assert grade["evaluator_model"] == "evidence"
    assert all(
        result["evaluator_provider"] == "evidence"
        and result["evaluator_model"] == "evidence"
        for result in grade["question_results"]
    )
