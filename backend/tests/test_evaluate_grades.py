import json

import pytest

from evaluate_grades import main, summarize_scores


def test_csv_command_reports_accuracy_against_teacher_scores(tmp_path, capsys):
    grades_file = tmp_path / "teacher-verified.csv"
    grades_file.write_text(
        "predicted_score,teacher_score,max_score\n8,9,10\n5,4,20\n",
        encoding="utf-8",
    )

    assert main([str(grades_file)]) == 0

    assert json.loads(capsys.readouterr().out) == {
        "examples": 2,
        "mean_absolute_error_marks": 1.0,
        "mean_absolute_error_percent": 7.5,
        "mean_bias_marks": 0.0,
        "exact_agreement_percent": 0.0,
    }


def test_summary_rejects_scores_outside_rubric_bounds():
    with pytest.raises(ValueError, match="between zero and max_score"):
        summarize_scores(
            [{"predicted_score": 11, "teacher_score": 9, "max_score": 10}]
        )


def test_csv_command_rejects_additional_columns_to_avoid_exporting_identifiers(
    tmp_path,
):
    grades_file = tmp_path / "grades.csv"
    grades_file.write_text(
        "student_id,predicted_score,teacher_score,max_score\n"
        "student-1,8,9,10\n",
        encoding="utf-8",
    )

    with pytest.raises(SystemExit) as error:
        main([str(grades_file)])

    assert error.value.code == 2
