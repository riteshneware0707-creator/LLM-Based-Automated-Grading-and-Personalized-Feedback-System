"""Modules 11-12: Storage & Analytics + Continuous Learning Loop.

SQLite (stdlib) for the MVP so the system runs anywhere with zero setup.
The schema mirrors the PostgreSQL design in the architecture doc
(submissions, grades, faculty_overrides) and ports directly: swap the
connection for psycopg and the same tables/queries apply.

Module 12 is a few-shot example store: faculty overrides are recorded
and the most recent corrections are fed back into the LLM prompt as
calibration examples. (Fine-tuning is out of scope for the timeline.)
"""

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(os.environ.get("GRADING_DB_PATH", Path(__file__).with_name("grading.db")))

SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions (
    id TEXT PRIMARY KEY,
    filename TEXT,
    registration_number TEXT,
    question_id TEXT,
    created_at TEXT,
    extraction_json TEXT,
    grade_json TEXT,
    total_score REAL,
    max_score REAL,
    percent REAL,
    confidence REAL,
    needs_faculty_review INTEGER,
    status TEXT DEFAULT 'graded'
);
CREATE TABLE IF NOT EXISTS batch_results (
    regno TEXT PRIMARY KEY,
    payload_json TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS faculty_overrides (
    id TEXT PRIMARY KEY,
    submission_id TEXT REFERENCES submissions(id),
    action TEXT,
    corrected_score REAL,
    note TEXT,
    created_at TEXT
);
"""


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(submissions)")
    }
    if "registration_number" not in columns:
        connection.execute("ALTER TABLE submissions ADD COLUMN registration_number TEXT")
        rows = connection.execute(
            "SELECT id, extraction_json FROM submissions"
        ).fetchall()
        for row in rows:
            extraction = json.loads(row["extraction_json"] or "{}")
            metadata = extraction.get("submission_metadata") or {}
            registration_number = str(
                metadata.get("registration_number") or ""
            ).strip().upper()
            if registration_number:
                connection.execute(
                    "UPDATE submissions SET registration_number = ? WHERE id = ?",
                    (registration_number, row["id"]),
                )
    return connection


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_submission(
    *, filename: str, question_id: str | None, extraction: dict, grade: dict
) -> str:
    submission_id = f"sub-{uuid.uuid4().hex[:8]}"
    metadata = extraction.get("submission_metadata") or {}
    registration_number = str(
        metadata.get("registration_number") or ""
    ).strip().upper() or None
    with _connect() as connection:
        connection.execute(
            "INSERT INTO submissions (id, filename, registration_number, question_id, created_at, "
            "extraction_json, grade_json, total_score, max_score, percent, "
            "confidence, needs_faculty_review, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                submission_id,
                filename,
                registration_number,
                question_id,
                _now(),
                json.dumps(extraction),
                json.dumps(grade),
                grade.get("total_score"),
                grade.get("max_score"),
                grade.get("percent"),
                grade.get("confidence"),
                1 if grade.get("needs_faculty_review") else 0,
                "needs_review" if grade.get("needs_faculty_review") else "graded",
            ),
        )
    return submission_id


def save_batch_student(student: dict[str, Any]) -> None:
    """Persist one graded batch student so they can look up their own
    result by registration number from any computer."""
    regno = str(student.get("regno") or "").upper()
    if not regno:
        return
    with _connect() as connection:
        connection.execute(
            "INSERT INTO batch_results (regno, payload_json, updated_at) "
            "VALUES (?,?,?) ON CONFLICT(regno) DO UPDATE SET "
            "payload_json = excluded.payload_json, updated_at = excluded.updated_at",
            (regno, json.dumps(student), _now()),
        )


def get_batch_student(regno: str) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT payload_json, updated_at FROM batch_results WHERE regno = ?",
            (regno.upper(),),
        ).fetchone()
    if not row:
        return None
    student = json.loads(row["payload_json"] or "{}")
    student["updatedAt"] = row["updated_at"]
    return student


def save_teacher_marking(
    regno: str, *, teacher_marks: float, teacher_question_marks: dict,
    review_comment: str,
) -> dict[str, Any] | None:
    student = get_batch_student(regno)
    if student is None:
        return None
    student["teacherMarks"] = teacher_marks
    student["teacherQuestionMarks"] = teacher_question_marks or {}
    student["reviewComment"] = review_comment
    student["status"] = "Teacher marked"
    save_batch_student(student)
    return get_batch_student(regno)


def get_submission(submission_id: str) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM submissions WHERE id = ?", (submission_id,)
        ).fetchone()
    if not row:
        return None
    result = dict(row)
    result["extraction"] = json.loads(result.pop("extraction_json") or "{}")
    result["grade"] = json.loads(result.pop("grade_json") or "{}")
    result["grade"]["submission_id"] = result["id"]
    return result


def get_submission_by_registration_number(registration_number: str) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT id FROM submissions WHERE upper(registration_number) = ? "
            "ORDER BY created_at DESC LIMIT 1",
            (registration_number.strip().upper(),),
        ).fetchone()
    return get_submission(row["id"]) if row else None


def save_submission_teacher_marking(
    submission_id: str, *, teacher_marks: float, review_comment: str
) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT grade_json FROM submissions WHERE id = ?", (submission_id,)
        ).fetchone()
        if not row:
            return None

        grade = json.loads(row["grade_json"] or "{}")
        grade["teacher_marks"] = teacher_marks
        grade["teacher_review_comment"] = review_comment
        grade["teacher_marked_at"] = _now()
        action = (
            "accept"
            if teacher_marks == grade.get("total_score")
            else "override"
        )
        connection.execute(
            "UPDATE submissions SET grade_json = ?, status = 'reviewed', "
            "needs_faculty_review = 0 WHERE id = ?",
            (json.dumps(grade), submission_id),
        )
        connection.execute(
            "INSERT INTO faculty_overrides (id, submission_id, action, "
            "corrected_score, note, created_at) VALUES (?,?,?,?,?,?)",
            (
                f"ovr-{uuid.uuid4().hex[:8]}",
                submission_id,
                action,
                teacher_marks,
                review_comment,
                _now(),
            ),
        )
    return get_submission(submission_id)


def review_queue() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id, filename, question_id, total_score, max_score, percent, "
            "confidence, grade_json, created_at FROM submissions "
            "WHERE needs_faculty_review = 1 AND status = 'needs_review' "
            "ORDER BY confidence ASC"
        ).fetchall()
    queue = []
    for row in rows:
        grade = json.loads(row["grade_json"] or "{}")
        queue.append(
            {
                "id": row["id"],
                "student": row["filename"] or row["id"],
                "question": row["question_id"] or "Unmatched question",
                "score": f"{row['total_score']} / {row['max_score']}",
                "confidence": row["confidence"],
                "reason": "; ".join(grade.get("confidence_reasons", [])) or "Low confidence",
                "created_at": row["created_at"],
            }
        )
    return queue


def record_override(
    submission_id: str, *, action: str, corrected_score: float | None, note: str = ""
) -> bool:
    with _connect() as connection:
        exists = connection.execute(
            "SELECT id FROM submissions WHERE id = ?", (submission_id,)
        ).fetchone()
        if not exists:
            return False
        connection.execute(
            "INSERT INTO faculty_overrides (id, submission_id, action, "
            "corrected_score, note, created_at) VALUES (?,?,?,?,?,?)",
            (f"ovr-{uuid.uuid4().hex[:8]}", submission_id, action, corrected_score, note, _now()),
        )
        connection.execute(
            "UPDATE submissions SET status = 'reviewed', needs_faculty_review = 0 WHERE id = ?",
            (submission_id,),
        )
    return True


def few_shot_examples(limit: int = 3) -> list[dict[str, Any]]:
    """Module 12: recent faculty corrections as prompt calibration examples."""
    with _connect() as connection:
        rows = connection.execute(
            "SELECT o.action, o.corrected_score, o.note, s.grade_json "
            "FROM faculty_overrides o JOIN submissions s ON s.id = o.submission_id "
            "ORDER BY o.created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    examples = []
    for row in rows:
        grade = json.loads(row["grade_json"] or "{}")
        examples.append(
            {
                "system_score": grade.get("total_score"),
                "faculty_action": row["action"],
                "corrected_score": row["corrected_score"],
                "note": row["note"],
                "criterion_evaluations": grade.get("criterion_evaluations", []),
            }
        )
    return examples


def calibration_dataset() -> list[dict[str, Any]]:
    """Export faculty-reviewed examples for offline calibration/retraining."""
    with _connect() as connection:
        rows = connection.execute(
            "SELECT o.action, o.corrected_score, o.note, s.question_id, "
            "s.extraction_json, s.grade_json, o.created_at "
            "FROM faculty_overrides o JOIN submissions s ON s.id = o.submission_id "
            "ORDER BY o.created_at ASC"
        ).fetchall()
    dataset = []
    for row in rows:
        extraction = json.loads(row["extraction_json"] or "{}")
        grade = json.loads(row["grade_json"] or "{}")
        dataset.append({
            "question_id": row["question_id"],
            "question": extraction.get("sections", {}).get("question", ""),
            "student_answer": extraction.get("sections", {}).get("student_answer", ""),
            "system_grade": grade.get("total_score"),
            "faculty_action": row["action"],
            "corrected_score": row["corrected_score"],
            "note": row["note"],
            "created_at": row["created_at"],
        })
    return dataset


def class_stats(question_id: str | None) -> dict[str, Any]:
    if not question_id:
        return {"submissions": 0}
    with _connect() as connection:
        rows = connection.execute(
            "SELECT percent, grade_json FROM submissions WHERE question_id = ?",
            (question_id,),
        ).fetchall()
    if not rows:
        return {"submissions": 0}
    percents = [r["percent"] for r in rows if r["percent"] is not None]
    issues: dict[str, int] = {}
    for row in rows:
        grade = json.loads(row["grade_json"] or "{}")
        for evaluation in grade.get("criterion_evaluations", []):
            for error in evaluation.get("errors", []):
                issues[error] = issues.get(error, 0) + 1
    common = max(issues, key=issues.get) if issues else "none recorded"
    return {
        "submissions": len(rows),
        "average_percent": round(sum(percents) / len(percents), 1) if percents else 0,
        "common_issue": common,
    }


def analytics() -> dict[str, Any]:
    with _connect() as connection:
        total = connection.execute("SELECT COUNT(*) c FROM submissions").fetchone()["c"]
        pending = connection.execute(
            "SELECT COUNT(*) c FROM submissions WHERE status = 'needs_review'"
        ).fetchone()["c"]
        average = connection.execute(
            "SELECT AVG(percent) a FROM submissions"
        ).fetchone()["a"]
        overrides = connection.execute(
            "SELECT COUNT(*) c FROM faculty_overrides"
        ).fetchone()["c"]
    return {
        "submissions": total,
        "pending_review": pending,
        "average_percent": round(average, 1) if average is not None else None,
        "faculty_overrides": overrides,
    }
