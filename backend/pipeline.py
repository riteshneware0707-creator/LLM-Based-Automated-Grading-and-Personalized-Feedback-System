"""End-to-end grading pipeline: Modules 3-12 over an extraction result."""

from typing import Any

import storage
from evaluation import EvidenceEvaluator, get_evaluator
from rubric import match_question, parse_rubric, rubric_is_usable
from sandbox import run_tests
from scoring_feedback import confidence_check, generate_feedback, score
from static_analysis import analyze_code

NO_CODE_MESSAGE = (
    "No code block was found in this PDF. Check that you uploaded the correct "
    "programming submission and that its code is selectable text. Scanned code "
    "pages need OCR. No grade was created."
)
NO_CONTEXT_MESSAGE = (
    "This PDF contains code, but no assignment question or rubric was found. "
    "Upload the correct programming submission or include its assignment context. "
    "No grade was created."
)


class SubmissionValidationError(ValueError):
    """Raised when an uploaded document cannot be graded as a submission."""


def _has_extracted_code(extraction: dict[str, Any]) -> bool:
    code_blocks = extraction.get("code_blocks") or []
    questions = extraction.get("questions") or []
    return any(
        isinstance(block, dict)
        and isinstance(block.get("code"), str)
        and bool(block["code"].strip())
        for block in code_blocks
    ) or any(
        isinstance(question, dict)
        and isinstance(question.get("code"), str)
        and bool(question["code"].strip())
        for question in questions
    )


def _has_assignment_context(
    extraction: dict[str, Any], teacher_rubric: str
) -> bool:
    sections = extraction.get("sections") or {}
    questions = extraction.get("questions") or []
    return (
        (isinstance(sections, dict) and any(
            isinstance(sections.get(key), str) and sections[key].strip()
            for key in ("question", "rubric")
        ))
        or bool(teacher_rubric.strip())
        or any(
            isinstance(question, dict)
            and any(
                isinstance(question.get(key), str) and question[key].strip()
                for key in ("question", "rubric")
            )
            for question in questions
        )
    )


def _display_test_cases(test_cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    displayed = []
    for test in test_cases:
        hidden = bool(test.get("hidden"))
        displayed_test = {
            "id": test["id"],
            "hidden": hidden,
            "description": test.get("description", ""),
        }
        if not hidden:
            displayed_test["call"] = test.get("call")
            displayed_test["input"] = test.get("stdin", test.get("input"))
            displayed_test["expected"] = test.get(
                "expected", test.get("expected_output")
            )
        displayed.append(displayed_test)
    return displayed


def _grade_one(
    extraction: dict[str, Any],
    explicit_test_cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    sections = extraction.get("sections", {})
    code_blocks = extraction.get("code_blocks", [])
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
    has_code = bool(code.strip())
    language = code_block.get("language") or (
        extraction.get("static_analysis") or {}
    ).get("language")

    # Module 3: rubric criteria + question-bank match (test cases, topics)
    rubric_value = sections.get("rubric", "")
    rubric_text = rubric_value if isinstance(rubric_value, str) else ""
    criteria = parse_rubric(rubric_text)
    rubric_parseable = None
    if rubric_text.strip():
        rubric_parseable = rubric_is_usable(rubric_text)
    elif not isinstance(rubric_value, str) and rubric_value is not None:
        rubric_parseable = False
    bank_entry = match_question(sections.get("question", ""), code)

    # Module 4: static analysis (reuse extraction's analysis when present)
    static_analysis = (
        extraction.get("static_analysis")
        or analyze_code(code, language=language)
        if has_code
        else None
    )
    language = (static_analysis or {}).get("language") or language

    # Module 5: sandboxed execution against the matched test cases
    # An empty explicit list means "none extracted", not "run no tests":
    # fall back to the matched question-bank test cases.
    test_cases = explicit_test_cases or (bank_entry or {}).get("test_cases", [])
    test_summary = run_tests(code, test_cases, language=language) if has_code else {
        "passed": 0, "total": 0, "pass_rate": None,
        "first_failure": "No code was extracted", "results": [],
        "runner": "none", "load_error": None, "language": language,
    }

    # Module 6: rubric evaluation (configured LLM or evidence fallback)
    if has_code:
        evaluator = get_evaluator()
        evaluator_name = getattr(evaluator, "name", "evidence")
        evaluator_provider = getattr(evaluator, "provider", "evidence")
        evaluator_model = getattr(evaluator, "model_name", "evidence")
        try:
            if evaluator_name == "llm":
                evaluations = evaluator.evaluate(
                    criteria=criteria,
                    static_analysis=static_analysis,
                    test_summary=test_summary,
                    code=code,
                    question=sections.get("question", ""),
                    few_shot=storage.few_shot_examples(),
                )
            else:
                evaluations = evaluator.evaluate(
                    criteria=criteria,
                    static_analysis=static_analysis,
                    test_summary=test_summary,
                    code=code,
                )
        except Exception:
            # A failed LLM call must not fail grading: fall back to evidence.
            evaluations = EvidenceEvaluator().evaluate(
                criteria=criteria,
                static_analysis=static_analysis,
                test_summary=test_summary,
                code=code,
            )
            evaluator_name = "evidence (LLM fallback)"
            evaluator_provider = "evidence"
            evaluator_model = "evidence"
    else:
        evaluations = [
            {
                "criterion_id": criterion["id"],
                "description": criterion["description"],
                "marks_awarded": 0.0,
                "max_marks": float(criterion["max_marks"]),
                "justification": "No code was extracted, so this criterion could not be assessed.",
                "errors": ["No code was extracted; faculty review is required."],
            }
            for criterion in criteria
        ]
        evaluator_name = "evidence (no code)"
        evaluator_provider = "evidence"
        evaluator_model = "evidence"

    # Modules 7-8: scoring + confidence
    score_result = score(evaluations)
    confidence = confidence_check(
        percent=score_result["percent"],
        test_summary=test_summary,
        static_analysis=static_analysis,
        sections=sections,
        code_present=has_code,
        rubric_parseable=rubric_parseable,
    )

    # Modules 9-10: feedback + suggestions (class stats from Module 11)
    stats = storage.class_stats((bank_entry or {}).get("id"))
    feedback = generate_feedback(
        evaluations=evaluations,
        score_result=score_result,
        static_analysis=static_analysis,
        test_summary=test_summary,
        bank_entry=bank_entry,
        class_stats=stats,
    )

    grade = {
        **score_result,
        "language": language,
        "question_title": (bank_entry or {}).get("title", ""),
        "required_function": (bank_entry or {}).get("function_name"),
        "confidence": confidence["confidence"],
        "needs_faculty_review": confidence["needs_faculty_review"],
        "confidence_reasons": confidence["reasons"],
        "criterion_evaluations": evaluations,
        "test_summary": test_summary,
        "test_cases": _display_test_cases(test_cases),
        "static_analysis": static_analysis,
        "rubric_criteria": criteria,
        "question_id": (bank_entry or {}).get("id"),
        "evaluator": evaluator_name,
        "evaluator_provider": evaluator_provider,
        "evaluator_model": evaluator_model,
        **feedback,
    }

    return grade


def _grade_multiple_questions(
    extraction: dict[str, Any], filename: str, teacher_rubric: str = ""
) -> dict[str, Any]:
    question_results: list[dict[str, Any]] = []
    for question in extraction["questions"]:
        question_extraction = {
            **extraction,
            "sections": {
                "question": question["question"],
                # Teacher-provided rubric wins over any rubric in the PDF.
                "rubric": teacher_rubric or question["rubric"],
                "answer_key": "",
                "student_answer": question["student_answer"],
            },
            "code_blocks": [
                {"language": question["language"], "code": question["code"]}
            ],
            "static_analysis": analyze_code(
                question["code"],
                question.get("reference_code"),
                language=question.get("language"),
            ),
        }
        result = _grade_one(question_extraction, question.get("test_cases", []))
        result["question_label"] = question["id"]
        result["question_title"] = question["title"]
        result["question_prompt"] = question["question"]
        result["code"] = question["code"]
        result["prompt"] = question["question"]
        question_results.append(result)

    total_score = round(sum(result["total_score"] for result in question_results), 1)
    max_score = round(sum(result["max_score"] for result in question_results), 1)
    percent = round(100 * total_score / max_score, 1) if max_score else 0.0
    criterion_evaluations = []
    test_results = []
    reasons = []
    for question in question_results:
        for evaluation in question["criterion_evaluations"]:
            criterion_evaluations.append(
                {
                    **evaluation,
                    "criterion_id": (
                        f"{question['question_label']}_{evaluation['criterion_id']}"
                    ),
                    "question_label": question["question_label"],
                }
            )
        test_results.extend(
            {
                **test,
                "id": f"{question['question_label']}-{test['id']}",
            }
            for test in question["test_summary"]["results"]
        )
        reasons.extend(
            f"{question['question_label']}: {reason}"
            for reason in question["confidence_reasons"]
        )

    passed = sum(result["test_summary"]["passed"] for result in question_results)
    total_tests = sum(result["test_summary"]["total"] for result in question_results)
    first_failure = next(
        (
            result["test_summary"]["first_failure"]
            for result in question_results
            if result["test_summary"]["first_failure"]
        ),
        None,
    )
    confidence = round(
        min(result["confidence"] for result in question_results), 2
    )
    score_result = {
        "total_score": total_score,
        "max_score": max_score,
        "percent": percent,
    }
    test_summary = {
        "passed": passed,
        "total": total_tests,
        "pass_rate": round(passed / total_tests, 3) if total_tests else None,
        "first_failure": first_failure,
        "results": test_results,
        "runner": next(
            (result["test_summary"]["runner"] for result in question_results),
            "none",
        ),
        "load_error": None,
        "language": next(
            (result["test_summary"].get("language") for result in question_results),
            None,
        ),
    }
    feedback_parts = [
        f"{result['question_label']}: {result['student_feedback']}"
        for result in question_results
    ]
    grade = {
        **score_result,
        "language": test_summary["language"],
        "confidence": confidence,
        "needs_faculty_review": any(
            result["needs_faculty_review"] for result in question_results
        ),
        "confidence_reasons": reasons,
        "criterion_evaluations": criterion_evaluations,
        "test_summary": test_summary,
        "static_analysis": question_results[0]["static_analysis"],
        "rubric_criteria": [
            criterion
            for result in question_results
            for criterion in result["rubric_criteria"]
        ],
        "question_id": "multiple",
        "evaluator": (
            question_results[0]["evaluator"]
            if all(
                result["evaluator"] == question_results[0]["evaluator"]
                for result in question_results
            )
            else "mixed"
        ),
        "evaluator_provider": (
            question_results[0]["evaluator_provider"]
            if all(
                result["evaluator_provider"]
                == question_results[0]["evaluator_provider"]
                for result in question_results
            )
            else "mixed"
        ),
        "evaluator_model": (
            question_results[0]["evaluator_model"]
            if all(
                result["evaluator_model"]
                == question_results[0]["evaluator_model"]
                for result in question_results
            )
            else "mixed"
        ),
        "student_feedback": " ".join(feedback_parts),
        "teacher_summary": "Per-question results are available below.",
        "weak_topics": [
            topic
            for result in question_results
            for topic in result["weak_topics"]
        ],
        "question_results": question_results,
    }
    submission_id = storage.save_submission(
        filename=filename or extraction.get("filename", ""),
        question_id=grade["question_id"],
        extraction=extraction,
        grade=grade,
    )
    grade["submission_id"] = submission_id
    return grade


def grade_extraction(
    extraction: dict[str, Any], filename: str = "", teacher_rubric: str = ""
) -> dict[str, Any]:
    if not _has_extracted_code(extraction):
        raise SubmissionValidationError(NO_CODE_MESSAGE)
    if not _has_assignment_context(extraction, teacher_rubric):
        raise SubmissionValidationError(NO_CONTEXT_MESSAGE)

    questions = extraction.get("questions") or []
    if questions:
        return _grade_multiple_questions(extraction, filename, teacher_rubric)
    if teacher_rubric:
        extraction = {
            **extraction,
            "sections": {**extraction.get("sections", {}), "rubric": teacher_rubric},
        }

    grade = _grade_one(extraction)
    # Module 11: persist
    submission_id = storage.save_submission(
        filename=filename or extraction.get("filename", ""),
        question_id=grade["question_id"],
        extraction=extraction,
        grade=grade,
    )
    grade["submission_id"] = submission_id
    return grade
