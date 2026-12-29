"""Modules 7-10: Scoring, Confidence, Feedback, Topic Suggestion."""

import os
import json
import math
from typing import Any

from rubric import suggest_topics


def score(evaluations: list[dict[str, Any]]) -> dict[str, Any]:
    """Module 7: configurable weighted total from criterion evaluations.

    Rubric marks remain the source of truth. Optional per-criterion multipliers
    can be supplied through ``GRADING_CRITERION_WEIGHTS`` as JSON, e.g.
    ``{"correctness": 1.2, "style": 0.8}``, while preserving the rubric max.
    """
    try:
        multipliers = json.loads(os.environ.get("GRADING_CRITERION_WEIGHTS", "{}"))
    except (ValueError, TypeError) as error:
        raise ValueError("GRADING_CRITERION_WEIGHTS must be valid JSON.") from error
    if not isinstance(multipliers, dict):
        raise ValueError("GRADING_CRITERION_WEIGHTS must be a JSON object.")

    validated_multipliers: dict[str, float] = {}
    for criterion_id, value in multipliers.items():
        if (
            not isinstance(criterion_id, str)
            or isinstance(value, bool)
            or not isinstance(value, (int, float))
        ):
            raise ValueError("Criterion weights must map names to finite numbers.")
        try:
            multiplier = float(value)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError(
                f"Weight for {criterion_id!r} must be a finite non-negative number."
            ) from error
        if not math.isfinite(multiplier) or multiplier < 0:
            raise ValueError(
                f"Weight for {criterion_id!r} must be a finite non-negative number."
            )
        validated_multipliers[criterion_id] = multiplier

    weighted = []
    for evaluation in evaluations:
        try:
            raw_marks = evaluation["marks_awarded"]
            raw_max_marks = evaluation["max_marks"]
        except KeyError as error:
            raise ValueError("Each criterion needs numeric awarded and maximum marks.") from error
        if (
            isinstance(raw_marks, bool)
            or isinstance(raw_max_marks, bool)
            or not isinstance(raw_marks, (int, float))
            or not isinstance(raw_max_marks, (int, float))
        ):
            raise ValueError("Each criterion needs numeric awarded and maximum marks.")
        try:
            marks_awarded = float(raw_marks)
            max_marks = float(raw_max_marks)
        except OverflowError as error:
            raise ValueError(
                "Criterion marks must be finite and within rubric bounds."
            ) from error
        if (
            not math.isfinite(marks_awarded)
            or not math.isfinite(max_marks)
            or max_marks < 0
            or marks_awarded < 0
            or marks_awarded > max_marks
        ):
            raise ValueError("Criterion marks must be finite and within rubric bounds.")
        evaluation = {
            **evaluation,
            "marks_awarded": marks_awarded,
            "max_marks": max_marks,
        }
        multiplier = validated_multipliers.get(evaluation["criterion_id"], 1.0)
        weighted.append((evaluation, multiplier))
    try:
        total = math.fsum(e["marks_awarded"] * multiplier for e, multiplier in weighted)
        maximum = math.fsum(e["max_marks"] for e in evaluations)
        # Normalize optional multipliers so the score remains on the rubric scale.
        multiplier_total = math.fsum(
            e["max_marks"] * multiplier for e, multiplier in weighted
        )
    except OverflowError as error:
        raise ValueError("Criterion marks and weights are too large to score.") from error
    if not all(math.isfinite(value) for value in (total, maximum, multiplier_total)):
        raise ValueError("Criterion marks and weights must produce a finite score.")
    if evaluations and maximum <= 0:
        raise ValueError("A rubric must have a positive total mark value.")
    if evaluations and maximum and not multiplier_total:
        raise ValueError("At least one criterion weight must be greater than zero.")
    return {
        "total_score": round(maximum * (total / multiplier_total), 1) if multiplier_total else 0.0,
        "max_score": round(maximum, 1),
        "percent": round(100 * (total / multiplier_total), 1) if multiplier_total else 0.0,
        "scoring_method": "weighted_rubric",
    }


def confidence_check(
    *,
    percent: float,
    test_summary: dict[str, Any] | None,
    static_analysis: dict[str, Any] | None,
    sections: dict[str, str],
    code_present: bool | None = None,
    rubric_parseable: bool | None = None,
) -> dict[str, Any]:
    """Module 8 (rule-based MVP): flag gradings a human should also review.

    Rules instead of logprob sampling: they are provider-independent,
    free, and explainable to faculty. Borderline/disagreement cases are
    exactly the ones self-consistency sampling would also catch.
    """
    reasons: list[str] = []
    confidence = 0.95
    signals: dict[str, float] = {"base": 0.95}
    analysis = static_analysis or {}

    if code_present is False:
        confidence -= 0.55
        signals["no_code"] = -0.55
        reasons.append("No code was extracted; the score requires faculty review")
    if rubric_parseable is False:
        confidence -= 0.35
        signals["invalid_rubric"] = -0.35
        reasons.append(
            "Rubric text could not be parsed; default criteria were used"
        )
    if not analysis.get("syntax_ok", True):
        confidence -= 0.35
        signals["syntax"] = -0.35
        reasons.append("Code has a syntax error; partial credit is uncertain")
    if not sections.get("rubric"):
        confidence -= 0.2
        signals["missing_rubric"] = -0.2
        reasons.append("No rubric section was detected in the PDF")
    if not sections.get("question"):
        confidence -= 0.3
        signals["missing_question"] = -0.3
        reasons.append("No question section was detected; assignment relevance needs review")
    if not sections.get("student_answer"):
        confidence -= 0.3
        signals["missing_student_answer"] = -0.3
        reasons.append("No student-answer section was detected")

    pass_rate = (test_summary or {}).get("pass_rate")
    if pass_rate is not None:
        disagreement = abs(pass_rate * 100 - percent)
        if disagreement > 35:
            confidence -= 0.35
            signals["evidence_disagreement"] = -0.35
            reasons.append("LLM/evidence score and test pass-rate disagree")
        elif disagreement > 20:
            confidence -= 0.15
            signals["evidence_difference"] = -0.15
            reasons.append("Score and test pass-rate differ noticeably")
    else:
        confidence -= 0.1
        signals["no_tests"] = -0.1
        reasons.append("No test cases available for this question")

    if 40 <= percent <= 60:
        confidence -= 0.1
        signals["borderline_score"] = -0.1
        reasons.append("Borderline score between rubric bands")

    confidence = round(max(0.05, min(0.99, confidence)), 2)
    return {
        "confidence": confidence,
        "needs_faculty_review": confidence < 0.7,
        "reasons": reasons,
        "signals": signals,
        "calibration_method": "evidence_consistency_thresholds",
    }


def _weak_topics(
    evaluations: list[dict[str, Any]],
    static_analysis: dict[str, Any] | None,
    test_summary: dict[str, Any] | None,
) -> list[str]:
    topics: list[str] = []
    analysis = static_analysis or {}
    if not analysis.get("syntax_ok", True):
        topics.append("Syntax accuracy")
    first_failure = (test_summary or {}).get("first_failure") or ""
    if "IndexError" in first_failure or "empty" in first_failure:
        topics.append("Edge-case handling")
        topics.append("List indexing safety")
    if not analysis.get("has_conditional", True):
        topics.append("Edge-case handling")
    if analysis.get("has_recursion") and any(
        e["marks_awarded"] < e["max_marks"] for e in evaluations
    ):
        topics.append("Recursion base cases")
    for evaluation in evaluations:
        if evaluation["marks_awarded"] < evaluation["max_marks"] * 0.6:
            if "correct" in evaluation["criterion_id"]:
                topics.append("Edge-case handling")
            elif "logic" in evaluation["criterion_id"]:
                topics.append("Loop logic")
    # Preserve order, drop duplicates.
    return list(dict.fromkeys(topics))


def generate_feedback(
    *,
    evaluations: list[dict[str, Any]],
    score_result: dict[str, Any],
    static_analysis: dict[str, Any] | None,
    test_summary: dict[str, Any] | None,
    bank_entry: dict[str, Any] | None,
    class_stats: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Module 9 (template MVP; LLM wording when a provider is configured
    is handled by Module 6 justifications) + Module 10 suggestions."""
    errors: list[str] = []
    strengths: list[str] = []
    for evaluation in evaluations:
        errors.extend(evaluation["errors"])
        if evaluation["marks_awarded"] == evaluation["max_marks"]:
            strengths.append(evaluation["description"].lower())

    percent = score_result["percent"]
    if percent >= 90:
        opening = "Excellent work — this submission meets the rubric in full."
    elif percent >= 70:
        opening = "Good structure overall — most of the rubric is met."
    elif percent >= 40:
        opening = "Partially there — the core idea is present but key cases are missing."
    else:
        opening = "This submission needs significant rework before it meets the rubric."

    parts = [opening]
    if strengths:
        parts.append(f"Full marks for: {', '.join(strengths)}.")
    if errors:
        parts.append("Main issue: " + errors[0].rstrip(".") + ".")
        if len(errors) > 1:
            parts.append("Also check: " + "; ".join(e.rstrip(".") for e in errors[1:3]) + ".")
    if test_summary and test_summary.get("total"):
        parts.append(
            f"Your code passed {test_summary['passed']} of {test_summary['total']} test cases."
        )
    student_feedback = " ".join(parts)

    teacher_summary = "No class data yet for this question."
    if class_stats and class_stats.get("submissions", 0) >= 3:
        teacher_summary = (
            f"Class trend across {class_stats['submissions']} submissions: "
            f"average {class_stats['average_percent']}%. "
            f"Most common issue: {class_stats.get('common_issue', 'n/a')}."
        )

    weak = _weak_topics(evaluations, static_analysis, test_summary)
    action_items = []
    for error in errors[:3]:
        action_items.append(f"Fix: {error.rstrip('.')}")
    if not action_items and percent >= 90:
        action_items.append("Keep testing boundary cases and documenting your approach.")
    teacher_insights = {
        "strengths": strengths,
        "error_count": len(errors),
        "pass_rate": (test_summary or {}).get("pass_rate"),
    }
    return {
        "student_feedback": student_feedback,
        "teacher_summary": teacher_summary,
        "weak_topics": suggest_topics(weak, bank_entry),
        "student_action_items": action_items,
        "teacher_insights": teacher_insights,
        "feedback_version": "structured-v1",
    }
