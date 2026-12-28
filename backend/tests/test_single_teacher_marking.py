import asyncio

import pytest
from fastapi import HTTPException

import main
import storage


def create_submission(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "grading.db")
    extraction = {
        "filename": "student.pdf",
        "submission_metadata": {"registration_number": "25BCE1234"},
        "sections": {"question": "Write a function.", "rubric": ""},
        "code_blocks": [{"language": "python", "code": "def answer():\n    return 1"}],
        "extracted_text": "",
    }
    grade = {
        "total_score": 6.0,
        "max_score": 10.0,
        "percent": 60.0,
        "confidence": 0.6,
        "needs_faculty_review": True,
        "test_summary": {"passed": 0, "total": 0, "results": []},
        "static_analysis": {"syntax_ok": True, "functions": []},
        "criterion_evaluations": [],
        "student_feedback": "Review the implementation.",
        "language": "python",
    }
    submission_id = storage.save_submission(
        filename=extraction["filename"],
        question_id=None,
        extraction=extraction,
        grade=grade,
    )
    return submission_id


def test_single_submission_teacher_marking_persists_and_student_can_look_it_up(
    tmp_path, monkeypatch
):
    submission_id = create_submission(tmp_path, monkeypatch)
    storage.save_batch_student(
        {
            "regno": "25BCE1234",
            "llmMarks": 4.0,
            "maxMarks": 10.0,
            "teacherMarks": None,
        }
    )

    saved = asyncio.run(
        main.save_single_submission_teacher_marking(
            submission_id,
            main.SingleSubmissionTeacherMarkingRequest(
                teacherMarks=8.0,
                reviewComment="Correct approach with one minor issue.",
            ),
        )
    )

    assert saved["submission"]["grade"]["teacher_marks"] == 8.0
    assert saved["submission"]["grade"]["submission_id"] == submission_id
    student_result = asyncio.run(main.get_student_result("25bce1234"))
    assert student_result["student"]["teacherMarks"] == 8.0
    assert student_result["student"]["reviewComment"] == "Correct approach with one minor issue."
    assert student_result["student"]["status"] == "Teacher marked"


@pytest.mark.parametrize(
    ("teacher_marks", "review_comment"),
    [(11.0, "Too high"), (5.0, "")],
)
def test_single_submission_rejects_invalid_teacher_marking(
    tmp_path, monkeypatch, teacher_marks, review_comment
):
    submission_id = create_submission(tmp_path, monkeypatch)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            main.save_single_submission_teacher_marking(
                submission_id,
                main.SingleSubmissionTeacherMarkingRequest(
                    teacherMarks=teacher_marks,
                    reviewComment=review_comment,
                ),
            )
        )

    assert error.value.status_code == 422
    assert storage.get_submission(submission_id)["grade"].get("teacher_marks") is None
