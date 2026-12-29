import asyncio
import io
import zipfile

import pytest
import pymupdf as fitz
from fastapi import HTTPException

import main


class FakeUpload:
    filename = "submissions.zip"

    def __init__(self, contents):
        self.contents = contents

    async def read(self, size=-1):
        return self.contents if size < 0 else self.contents[:size]


def make_archive(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for filename, contents in entries:
            archive.writestr(filename, contents)
    return buffer.getvalue()


def test_batch_rejects_empty_zip():
    upload = FakeUpload(make_archive([]))

    with pytest.raises(HTTPException) as error:
        asyncio.run(main.create_batch_submission(upload))

    assert error.value.status_code == 422
    assert "at least one PDF" in error.value.detail


def test_batch_rejects_oversized_zip_before_opening_it(monkeypatch):
    monkeypatch.setattr(main, "MAX_BATCH_ARCHIVE_SIZE", 8)
    upload = FakeUpload(b"z" * 9)

    with pytest.raises(HTTPException) as error:
        asyncio.run(main.create_batch_submission(upload))

    assert error.value.status_code == 413
    assert "Maximum size is 100 MiB" in error.value.detail


def test_batch_rejects_duplicate_registration_numbers():
    upload = FakeUpload(
        make_archive(
            [
                ("morning/25BCE1234.pdf", b"%PDF-one"),
                ("afternoon/25bce1234.PDF", b"%PDF-two"),
            ]
        )
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(main.create_batch_submission(upload))

    assert error.value.status_code == 422
    assert "Duplicate registration numbers" in error.value.detail


@pytest.mark.parametrize(
    ("marks", "message"),
    [
        ("NaN", "finite positive number"),
        ("Infinity", "finite positive number"),
        ("0", "finite positive number"),
        ("-1", "finite positive number"),
        ("9" * 400, "finite positive number"),
        ("true", "must be a number"),
        ('"5"', "must be a number"),
    ],
)
def test_batch_rejects_non_finite_or_non_positive_rubric_marks(marks, message):
    upload = FakeUpload(
        make_archive([("25BCE1234.pdf", b"%PDF-valid-placeholder")])
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            main.create_batch_submission(
                upload,
                rubric=f'[{{"label":"Correctness","max":{marks}}}]',
                rubric_text="",
                rubric_file=None,
            )
        )

    assert error.value.status_code == 422
    assert message in error.value.detail


@pytest.mark.parametrize("rubric", ["[]", "[null]"])
def test_batch_rejects_empty_or_malformed_rubric_rows(rubric):
    upload = FakeUpload(
        make_archive([("25BCE1234.pdf", b"%PDF-valid-placeholder")])
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            main.create_batch_submission(
                upload,
                rubric=rubric,
                rubric_text="",
                rubric_file=None,
            )
        )

    assert error.value.status_code == 422


def test_batch_checks_pdf_size_before_reading_entry_contents(monkeypatch):
    monkeypatch.setattr(main, "MAX_PDF_SIZE", 8)
    upload = FakeUpload(
        make_archive([("25BCE1234.pdf", b"%PDF-more-than-eight-bytes")])
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            main.create_batch_submission(
                upload,
                rubric="",
                rubric_text="",
                rubric_file=None,
            )
        )

    assert error.value.status_code == 422
    assert error.value.detail["errors"][0]["error"] == (
        "PDF is too large. Maximum size is 20 MB."
    )


def test_batch_reports_code_free_pdf_without_grading_or_persisting(monkeypatch):
    document = fitz.open()
    document.new_page()
    blank_pdf = document.tobytes()
    document.close()
    upload = FakeUpload(make_archive([("25BCE1234.pdf", blank_pdf)]))
    monkeypatch.setattr(
        main.storage,
        "save_batch_student",
        lambda student: pytest.fail("A rejected PDF must not be persisted"),
    )
    monkeypatch.setattr(
        main.storage,
        "save_submission",
        lambda **kwargs: pytest.fail("A rejected PDF must not be persisted"),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            main.create_batch_submission(
                upload,
                rubric="",
                rubric_text="",
                rubric_file=None,
            )
        )

    assert error.value.status_code == 422
    assert "No code block was found" in error.value.detail["errors"][0]["error"]


def test_batch_rejects_oversized_rubric_file(monkeypatch):
    monkeypatch.setattr(main, "MAX_PDF_SIZE", 8)
    upload = FakeUpload(
        make_archive([("25BCE1234.pdf", b"%PDF-ok")])
    )
    rubric_file = FakeUpload(b"rubric-too-large")
    rubric_file.filename = "rubric.txt"

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            main.create_batch_submission(
                upload,
                rubric="",
                rubric_text="",
                rubric_file=rubric_file,
            )
        )

    assert error.value.status_code == 413
    assert "Rubric file is too large" in error.value.detail
