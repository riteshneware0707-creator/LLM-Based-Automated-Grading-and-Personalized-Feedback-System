import io
import json
import urllib.request

import pytest

from evaluation import EvidenceEvaluator, LLMEvaluator, get_evaluator


def test_anthropic_defaults_to_claude_sonnet_5_5(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data)
        return io.BytesIO(json.dumps({"content": [{"text": "{}"}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    assert LLMEvaluator("anthropic", "test-key")._call("grade code") == "{}"
    assert captured["payload"]["model"] == "claude-sonnet-5-5"


def test_ollama_uses_qwen_coder_and_json_mode(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data)
        captured["timeout"] = timeout
        return io.BytesIO(json.dumps({"response": "{}"}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    assert LLMEvaluator("ollama", "")._call("grade code") == "{}"
    assert captured["payload"]["model"] == "qwen2.5-coder:7b"
    assert captured["payload"]["format"] == "json"
    assert captured["payload"]["stream"] is False
    assert captured["timeout"] == 300


def test_gemini_uses_flash_json_mode_and_keeps_api_key_out_of_url(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = request.headers
        captured["payload"] = json.loads(request.data)
        captured["timeout"] = timeout
        return io.BytesIO(
            json.dumps(
                {
                    "candidates": [
                        {"content": {"parts": [{"text": '{"criterion_evaluations":[]}'}]}}
                    ]
                }
            ).encode()
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    result = LLMEvaluator("gemini", "secret-test-key")._call("grade code")

    assert result == '{"criterion_evaluations":[]}'
    assert LLMEvaluator("gemini", "test-key").model_name == "gemini-3.6-flash"
    assert "gemini-3.6-flash:generateContent" in captured["url"]
    assert "secret-test-key" not in captured["url"]
    assert captured["headers"]["X-goog-api-key"] == "secret-test-key"
    assert captured["payload"]["contents"][0]["parts"][0]["text"] == "grade code"
    assert captured["payload"]["generationConfig"] == {
        "temperature": 0,
        "responseMimeType": "application/json",
    }
    assert captured["timeout"] == 60


def test_gemini_model_can_be_configured(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-flash")
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        return io.BytesIO(
            json.dumps(
                {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
            ).encode()
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    LLMEvaluator("gemini", "test-key")._call("grade code")

    assert LLMEvaluator("gemini", "test-key").model_name == "gemini-test-flash"
    assert "/gemini-test-flash:generateContent" in captured["url"]


def test_local_ollama_is_default_without_api_keys(monkeypatch):
    monkeypatch.delenv("GRADING_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    evaluator = get_evaluator()

    assert evaluator.provider == "ollama"


def test_gemini_is_selected_when_api_key_is_present(monkeypatch):
    monkeypatch.delenv("GRADING_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    evaluator = get_evaluator()

    assert evaluator.provider == "gemini"
    assert evaluator.api_key == "test-key"


def test_forced_gemini_requires_api_key(monkeypatch):
    monkeypatch.setenv("GRADING_LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        get_evaluator()


@pytest.mark.parametrize(
    ("evaluations", "message"),
    [
        (
            [
                {"criterion_id": "correctness", "marks_awarded": 5},
                {"criterion_id": "correctness", "marks_awarded": 5},
            ],
            "duplicate",
        ),
        (
            [
                {"criterion_id": "correctness", "marks_awarded": float("nan")},
                {"criterion_id": "logic", "marks_awarded": 0},
            ],
            "finite",
        ),
        (
            [
                {"criterion_id": "correctness", "marks_awarded": True},
                {"criterion_id": "logic", "marks_awarded": 0},
            ],
            "numeric",
        ),
        (
            [
                {"criterion_id": "correctness", "marks_awarded": 10**400},
                {"criterion_id": "logic", "marks_awarded": 0},
            ],
            "numeric",
        ),
        (
            [
                {"criterion_id": "correctness", "marks_awarded": 5},
                {"criterion_id": "logic"},
            ],
            "missing awarded marks",
        ),
    ],
)
def test_llm_rejects_malformed_criterion_results(monkeypatch, evaluations, message):
    evaluator = LLMEvaluator("gemini", "test-key")
    response = json.dumps({"criterion_evaluations": evaluations})
    monkeypatch.setattr(evaluator, "_call", lambda prompt: response)
    criteria = [
        {"id": "correctness", "description": "Correctness", "max_marks": 5},
        {"id": "logic", "description": "Logic", "max_marks": 5},
    ]

    with pytest.raises(ValueError, match=message):
        evaluator.evaluate(
            criteria=criteria,
            static_analysis=None,
            test_summary=None,
            code="def solve():\n    return 1",
        )


def test_evaluators_keep_small_fractional_rubric_marks_in_bounds(monkeypatch):
    criteria = [{"id": "style", "description": "Style", "max_marks": 0.3}]
    evidence_result = EvidenceEvaluator().evaluate(
        criteria=criteria,
        static_analysis={"syntax_ok": True},
        test_summary=None,
        code="pass",
    )
    evaluator = LLMEvaluator("gemini", "test-key")
    response = json.dumps(
        {"criterion_evaluations": [{"criterion_id": "style", "marks_awarded": 0.3}]}
    )
    monkeypatch.setattr(evaluator, "_call", lambda prompt: response)
    llm_result = evaluator.evaluate(
        criteria=criteria,
        static_analysis=None,
        test_summary=None,
        code="pass",
    )

    assert evidence_result[0]["marks_awarded"] == 0.3
    assert llm_result[0]["marks_awarded"] == 0.3
