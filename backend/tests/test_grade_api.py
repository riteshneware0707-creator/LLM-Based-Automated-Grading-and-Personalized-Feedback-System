import asyncio

import pytest
from fastapi import HTTPException

import main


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
