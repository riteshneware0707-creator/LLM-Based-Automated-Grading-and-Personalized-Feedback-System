import pipeline


class MockGeminiEvaluator:
    name = "llm"
    provider = "gemini"
    model_name = "gemini-test-flash"

    def __init__(self, fail=False):
        self.fail = fail

    def evaluate(self, *, criteria, **kwargs):
        if self.fail:
            raise RuntimeError("mock model failure")
        return [
            {
                "criterion_id": criterion["id"],
                "description": criterion["description"],
                "marks_awarded": criterion["max_marks"],
                "max_marks": criterion["max_marks"],
                "justification": "Mock evaluation.",
                "errors": [],
            }
            for criterion in criteria
        ]


def grade_with_mock_evaluator(monkeypatch, evaluator):
    monkeypatch.setattr(pipeline, "get_evaluator", lambda: evaluator)
    monkeypatch.setattr(pipeline.storage, "few_shot_examples", lambda: [])
    monkeypatch.setattr(pipeline.storage, "class_stats", lambda _: {"submissions": 0})
    monkeypatch.setattr(
        pipeline,
        "run_tests",
        lambda *args, **kwargs: {
            "passed": 0,
            "total": 0,
            "pass_rate": None,
            "first_failure": None,
            "results": [],
            "runner": "mock",
            "load_error": None,
            "language": "python",
        },
    )
    return pipeline._grade_one(
        {
            "sections": {
                "question": "Write an add function.",
                "rubric": "Correctness: 5",
            },
            "code_blocks": [
                {"language": "python", "code": "def add(a, b):\n    return a + b"}
            ],
        },
        explicit_test_cases=[],
    )


def test_grade_reports_provider_and_model_used(monkeypatch):
    grade = grade_with_mock_evaluator(monkeypatch, MockGeminiEvaluator())

    assert grade["evaluator"] == "llm"
    assert grade["evaluator_provider"] == "gemini"
    assert grade["evaluator_model"] == "gemini-test-flash"


def test_grade_reports_evidence_when_llm_falls_back(monkeypatch):
    grade = grade_with_mock_evaluator(
        monkeypatch, MockGeminiEvaluator(fail=True)
    )

    assert grade["evaluator"] == "evidence (LLM fallback)"
    assert grade["evaluator_provider"] == "evidence"
    assert grade["evaluator_model"] == "evidence"
