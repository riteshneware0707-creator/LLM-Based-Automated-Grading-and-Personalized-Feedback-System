import io
import json
import urllib.request

from evaluation import LLMEvaluator, get_evaluator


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


def test_local_ollama_is_default_without_api_keys(monkeypatch):
    monkeypatch.delenv("GRADING_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    evaluator = get_evaluator()

    assert evaluator.provider == "ollama"
