import asyncio

import pytest
import pymupdf as fitz
from fastapi import HTTPException

import main
from main import (
    extract_code_blocks,
    extract_question_submissions,
    extract_sections,
    extract_submission_metadata,
    normalize_text,
    parse_pdf,
)


class FakeUpload:
    def __init__(self, filename, content_type, contents):
        self.filename = filename
        self.content_type = content_type
        self.contents = contents

    async def read(self, size=-1):
        return self.contents if size < 0 else self.contents[:size]


def test_normalize_text_preserves_indentation_and_cleans_pdf_artifacts():
    assert normalize_text("  def main():\r\n\u200b    print('ok')\u00a0") == (
        "  def main():\n    print('ok')"
    )


def test_extract_sections_reads_expected_submission_labels():
    sections = extract_sections(
        "Question:\nWrite a function.\n\nRubric:\nCorrectness: 5\n\n"
        "Student Answer:\ndef add(a, b):\n    return a + b"
    )
    assert sections["question"] == "Write a function."
    assert sections["rubric"] == "Correctness: 5"
    assert sections["student_answer"] == "def add(a, b):\n    return a + b"


def test_extract_sections_handles_wrapped_and_inline_headings():
    sections = extract_sections(
        "Question: Add two numbers.\nStudent\nAnswer:\ndef add(a, b):\n    return a + b"
    )

    assert sections["question"] == "Add two numbers."
    assert sections["student_answer"] == "def add(a, b):\n    return a + b"


def test_extract_submission_metadata_from_common_labels():
    metadata = extract_submission_metadata(
        "Student Name: Anika Shah | Reg No: 25BCE1234 | Submission Date: 2026-12-15\n"
        "Total Marks: 8/10\nQ1: 8/10\nQuestion 2 Marks: 5 out of 6"
    )

    assert metadata["student_name"] == "Anika Shah"
    assert metadata["registration_number"] == "25BCE1234"
    assert metadata["submission_date"] == "2026-12-15"
    assert metadata["document_total_marks"] == "8/10"
    assert metadata["document_total_score"] == {"awarded": 8.0, "maximum": 10.0}
    assert metadata["question_marks"] == [
        {"question": "Q1", "awarded": 8.0, "maximum": 10.0},
        {"question": "Question 2", "awarded": 5.0, "maximum": 6.0},
    ]


def test_extract_code_from_fenced_answer_and_remove_common_indent():
    blocks = extract_code_blocks(
        "Student Answer:\n```python\n    def add(a, b):\n        return a + b\n```",
        "```python\n    def add(a, b):\n        return a + b\n```",
    )
    assert blocks == [{"language": "python", "code": "def add(a, b):\n    return a + b"}]


def test_detects_java_when_pdf_has_stale_python_fence():
    blocks = extract_code_blocks(
        "```python\npublic class Main {\n  public static void main(String[] args) {\n    System.out.println(\"ok\");\n  }\n}\n```",
        "```python\npublic class Main {\n  public static void main(String[] args) {\n    System.out.println(\"ok\");\n  }\n}\n```",
    )

    assert blocks[0]["language"] == "java"


def test_extract_code_prefers_student_answer_over_reference_code():
    text = (
        "Answer Key:\n```python\nreference_solution()\n```\n"
        "Student Answer:\n```python\nstudent_solution()\n```"
    )
    sections = extract_sections(text)

    assert extract_code_blocks(text, sections["student_answer"]) == [
        {"language": "python", "code": "student_solution()"}
    ]


def test_parse_pdf_returns_structured_sections_and_code():
    document = fitz.open()
    page = document.new_page()
    page.insert_textbox(
        fitz.Rect(40, 40, 560, 780),
        "Question:\nWrite a function.\n\nStudent Answer:\n"
        "```python\n\ndef add(a, b):\n    return a + b\n```",
    )
    pdf_bytes = document.tobytes()
    document.close()

    result = parse_pdf(pdf_bytes)
    assert result["page_count"] == 1
    assert result["sections"]["question"] == "Write a function."
    assert result["code_blocks"][0]["language"] == "python"
    assert "def add" in result["code_blocks"][0]["code"]


def test_parse_pdf_warns_for_blank_and_unrelated_documents():
    blank_document = fitz.open()
    blank_document.new_page()
    blank_pdf = blank_document.tobytes()
    blank_document.close()

    unrelated_document = fitz.open()
    unrelated_page = unrelated_document.new_page()
    unrelated_page.insert_text((40, 60), "Meeting agenda: bring snacks.")
    unrelated_pdf = unrelated_document.tobytes()
    unrelated_document.close()

    blank_result = parse_pdf(blank_pdf)
    unrelated_result = parse_pdf(unrelated_pdf)

    assert blank_result["code_blocks"] == []
    assert any("scanned" in warning for warning in blank_result["warnings"])
    assert any("No code was extracted" in warning for warning in blank_result["warnings"])
    assert unrelated_result["code_blocks"] == []
    assert any("No code was extracted" in warning for warning in unrelated_result["warnings"])


def test_parse_pdf_rejects_unreadable_and_password_protected_files():
    with pytest.raises(HTTPException) as unreadable:
        parse_pdf(b"not a PDF")
    assert unreadable.value.status_code == 422

    encrypted_document = fitz.open()
    encrypted_document.new_page()
    encrypted_pdf = encrypted_document.tobytes(
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    encrypted_document.close()

    with pytest.raises(HTTPException) as encrypted:
        parse_pdf(encrypted_pdf)
    assert encrypted.value.status_code == 422


def test_extract_pdf_rejects_bad_signatures_and_oversized_uploads(monkeypatch):
    with pytest.raises(HTTPException) as bad_signature:
        asyncio.run(
            main.extract_pdf(
                FakeUpload("submission.pdf", "application/pdf", b"not a PDF")
            )
        )
    assert bad_signature.value.status_code == 415

    monkeypatch.setattr(main, "MAX_PDF_SIZE", 4)
    with pytest.raises(HTTPException) as too_large:
        asyncio.run(
            main.extract_pdf(
                FakeUpload("submission.pdf", "application/pdf", b"%PDF-oversized")
            )
        )
    assert too_large.value.status_code == 413


def test_parse_pdf_extracts_metadata_and_code_from_generic_headings():
    document = fitz.open()
    page = document.new_page()
    page.insert_textbox(
        fitz.Rect(40, 40, 560, 780),
        "Student Name: Anika Shah | Reg No: 25BCE1234 | Submission Date: 2026-12-15\n"
        "Total Marks: 8/10\nQ1: 8/10\n\n"
        "Question: Write a function.\nStudent Code:\n"
        "def add(a, b):\n    return a + b",
    )
    pdf_bytes = document.tobytes()
    document.close()

    result = parse_pdf(pdf_bytes)

    assert result["submission_metadata"]["student_name"] == "Anika Shah"
    assert result["submission_metadata"]["question_marks"] == [
        {"question": "Q1", "awarded": 8.0, "maximum": 10.0}
    ]
    assert len(result["code_blocks"]) == 1
    assert result["code_blocks"][0]["language"] == "python"
    assert result["code_blocks"][0]["code"] == (
        "def add(a, b):\n    return a + b"
    )


def test_extract_question_submissions_from_mult_question_lab_layout():
    text = (
        "Student Name\nRohan Kulkarni\nRegistration\nNo.\n25BCE1042\n"
        "Submission\nDate\n23 September 2026\nTotal Marks\n30 Marks (3 Questions)\n"
        "Question 1: Two Sum\nProblem Statement: Find two indices.\n"
        "EVALUATION RUBRIC (10 MARKS)\nCriterion\nExpected Details\nMax Marks\n"
        "4\nCorrectness\nChecks the result.\n3\nTime Complexity\nUse a map.\n"
        "3\nSpace & Code Quality\nKeep code clear.\n"
        "REFERENCE SOLUTION\ndef two_sum(nums, target):\n    return [0, 1]\n"
        "TEST CASES\nVisible Case 1: two_sum([2, 7], 9) → Expected Output: [0, 1]\n"
        "Hidden Case 1: two_sum([3, 3], 6) → Expected Output: [0, 1]\n"
        "STUDENT SUBMITTED ANSWER (Q1)\ndef two_sum(nums, target):\n"
        "    return [0, 1]\n"
        "Question 2: Is Even\nProblem Statement: Determine parity.\n"
        "EVALUATION RUBRIC (10 MARKS)\nCriterion\nExpected Details\nMax Marks\n"
        "10\nCorrectness\nChecks parity.\n"
        "REFERENCE SOLUTION\ndef is_even(n):\n    return n % 2 == 0\n"
        "TEST CASES\nVisible Case 1: is_even(4) → Expected Output: True\n"
        "STUDENT SUBMITTED ANSWER (Q2)\ndef is_even(n):\n"
        "    return n % 2 == 0"
    )

    metadata = extract_submission_metadata(text)
    questions = extract_question_submissions(text)

    assert metadata["student_name"] == "Rohan Kulkarni"
    assert metadata["registration_number"] == "25BCE1042"
    assert metadata["submission_date"] == "23 September 2026"
    assert metadata["document_total_marks"] == "30 Marks (3 Questions)"
    assert [question["id"] for question in questions] == ["q1", "q2"]
    assert questions[0]["code"] == (
        "def two_sum(nums, target):\n    return [0, 1]"
    )
    assert questions[0]["test_cases"] == [
        {
            "id": "visible-1",
            "call": "two_sum([2, 7], 9)",
            "expected": [0, 1],
            "hidden": False,
        },
        {
            "id": "hidden-2",
            "call": "two_sum([3, 3], 6)",
            "expected": [0, 1],
            "hidden": True,
        },
    ]
    assert "Correctness: 4 marks" in questions[0]["rubric"]


def test_parse_pdf_extracts_unfenced_code_from_page_with_repeated_watermark():
    document = fitz.open()
    page = document.new_page()
    for point in ((160, 110), (310, 220), (460, 330)):
        page.insert_text(point, "25BCE4323", fontsize=28, color=(0.8, 0.8, 0.8), rotate=90)
    page.insert_text((72, 470), "def calculate_total(items):", fontsize=11)
    page.insert_text((92, 490), "    total = 0", fontsize=11)
    page.insert_text((92, 510), "    for item in items:", fontsize=11)
    page.insert_text((112, 530), "        total += item", fontsize=11)
    page.insert_text((92, 550), "    return total", fontsize=11)
    pdf_bytes = document.tobytes()
    document.close()

    result = parse_pdf(pdf_bytes)

    assert "25BCE4323" not in result["extracted_text"]
    assert result["code_blocks"] == [
        {
            "language": "python",
            "code": (
                "def calculate_total(items):\n"
                "    total = 0\n"
                "    for item in items:\n"
                "        total += item\n"
                "    return total"
            ),
        }
    ]
