import asyncio

import pytest
import pymupdf as fitz
from fastapi import HTTPException

import main


class FakePdfUpload:
    filename = "blank.pdf"
    content_type = "application/pdf"

    def __init__(self, content):
        self.content = content

    async def read(self, size=-1):
        return self.content if size < 0 else self.content[:size]


@pytest.mark.parametrize(
    "extraction",
    [
        {"sections": []},
        {"code_blocks": [{"language": "python"}]},
        {"questions": [{"id": "q1"}]},
        {
            "questions": [
                {
                    "id": "q1",
                    "title": "Question",
                    "question": "Write code",
                    "rubric": "Correctness: 5",
                    "student_answer": "",
                    "code": "",
                    "test_cases": "not-a-list",
                }
            ]
        },
        {
            "questions": [
                {
                    "id": "q1",
                    "title": "Question",
                    "question": "Write code",
                    "rubric": "Correctness: 5",
                    "student_answer": "",
                    "code": "",
                    "test_cases": [{}],
                }
            ]
        },
        {
            "questions": [
                {
                    "id": "q1",
                    "title": "Question",
                    "question": "Write code",
                    "rubric": "Correctness: 5",
                    "student_answer": "",
                    "code": "",
                    "test_cases": [{"id": "same"}, {"id": "same"}],
                }
            ]
        },
    ],
)
def test_grade_api_rejects_malformed_extraction_shapes(extraction):
    with pytest.raises(HTTPException) as error:
        asyncio.run(main.grade(main.GradeRequest(extraction=extraction)))

    assert error.value.status_code == 422


@pytest.mark.parametrize(
    ("extraction", "message"),
    [
        (
            {
                "sections": {"question": "Write code", "rubric": "Correctness: 5"},
                "code_blocks": [],
            },
            "No code block was found",
        ),
        (
            {
                "sections": {"question": "", "rubric": ""},
                "code_blocks": [{"language": "python", "code": "def solve(): pass"}],
            },
            "no assignment question or rubric",
        ),
    ],
)
def test_grade_api_rejects_non_submissions_without_saving(extraction, message):
    with pytest.raises(HTTPException) as error:
        asyncio.run(main.grade(main.GradeRequest(extraction=extraction)))

    assert error.value.status_code == 422
    assert message in error.value.detail
    assert "No grade was created" in error.value.detail


def test_single_upload_returns_actionable_no_code_error_without_saving(monkeypatch):
    document = fitz.open()
    document.new_page()
    blank_pdf = document.tobytes()
    document.close()
    monkeypatch.setattr(
        main.storage,
        "save_submission",
        lambda **kwargs: pytest.fail("A rejected upload must not be persisted"),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(main.create_submission(FakePdfUpload(blank_pdf)))

    assert error.value.status_code == 422
    assert "No code block was found" in error.value.detail
    assert "No grade was created" in error.value.detail
