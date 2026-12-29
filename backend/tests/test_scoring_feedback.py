import pytest

from scoring_feedback import score


EVALUATIONS = [
    {"criterion_id": "correctness", "marks_awarded": 3, "max_marks": 5},
    {"criterion_id": "logic", "marks_awarded": 1, "max_marks": 5},
]


def test_score_normalizes_valid_criterion_weights(monkeypatch):
    monkeypatch.setenv(
        "GRADING_CRITERION_WEIGHTS",
        '{"correctness": 2, "logic": 0.5}',
    )

    result = score(EVALUATIONS)

    assert result["total_score"] == 5.2
    assert result["max_score"] == 10
    assert result["percent"] == 52


@pytest.mark.parametrize(
    "configured_weights",
    ["not-json", "[]", '{"correctness": -1}', '{"correctness": "NaN"}'],
)
def test_score_rejects_invalid_weight_configuration(monkeypatch, configured_weights):
    monkeypatch.setenv("GRADING_CRITERION_WEIGHTS", configured_weights)

    with pytest.raises(ValueError):
        score(EVALUATIONS)


@pytest.mark.parametrize(
    "evaluations",
    [
        [{"criterion_id": "correctness", "marks_awarded": "NaN", "max_marks": 5}],
        [{"criterion_id": "correctness", "marks_awarded": 10**400, "max_marks": 5}],
        [{"criterion_id": "correctness", "marks_awarded": 6, "max_marks": 5}],
        [{"criterion_id": "correctness", "marks_awarded": 0, "max_marks": 0}],
    ],
)
def test_score_rejects_non_finite_or_invalid_rubric_marks(monkeypatch, evaluations):
    monkeypatch.delenv("GRADING_CRITERION_WEIGHTS", raising=False)

    with pytest.raises(ValueError):
        score(evaluations)
