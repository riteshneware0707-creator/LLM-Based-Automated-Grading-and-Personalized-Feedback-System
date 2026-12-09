"""End-to-end grading pipeline: Modules 3-12 over an extraction result."""

from typing import Any

import storage
from evaluation import EvidenceEvaluator, get_evaluator
from rubric import match_question, parse_rubric
from sandbox import run_tests
from scoring_feedback import confidence_check, generate_feedback, score
from static_analysis import analyze_code


def grade_extraction(extraction: dict[str, Any], filename: str = "") -> dict[str, Any]:
    sections = extraction.get("sections", {})
    code_blocks = extraction.get("code_blocks", [])
    code = code_blocks[0]["code"] if code_blocks else ""

    # Module 3: rubric criteria + question-bank match (test cases, topics)
    criteria = parse_rubric(sections.get("rubric", ""))
    bank_entry = match_question(sections.get("question", ""), code)

    # Module 4: static analysis (reuse extraction's analysis when present)
    static_analysis = extraction.get("static_analysis") or (
        analyze_code(code) if code else None
    )

    # Module 5: sandboxed execution against the matched test cases
    test_cases = (bank_entry or {}).get("test_cases", [])
    test_summary = run_tests(code, test_cases) if code else {
        "passed": 0, "total": 0, "pass_rate": None,
        "first_failure": "No code was extracted", "results": [],
        "runner": "none", "load_error": None,
    }

    # Module 6: rubric evaluation (LLM when a key is configured)
    evaluator = get_evaluator()
    evaluator_name = getattr(evaluator, "name", "evidence")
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

    # Modules 7-8: scoring + confidence
    score_result = score(evaluations)
    confidence = confidence_check(
        percent=score_result["percent"],
        test_summary=test_summary,
        static_analysis=static_analysis,
        sections=sections,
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
        "confidence": confidence["confidence"],
        "needs_faculty_review": confidence["needs_faculty_review"],
        "confidence_reasons": confidence["reasons"],
        "criterion_evaluations": evaluations,
        "test_summary": test_summary,
        "static_analysis": static_analysis,
        "rubric_criteria": criteria,
        "question_id": (bank_entry or {}).get("id"),
        "evaluator": evaluator_name,
        **feedback,
    }

    # Module 11: persist
    submission_id = storage.save_submission(
        filename=filename or extraction.get("filename", ""),
        question_id=grade["question_id"],
        extraction=extraction,
        grade=grade,
    )
    grade["submission_id"] = submission_id
    return grade
