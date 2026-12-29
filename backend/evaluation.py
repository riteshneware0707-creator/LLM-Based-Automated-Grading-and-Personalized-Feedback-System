"""Module 6: LLM Rubric-Based Evaluation.

Two evaluators behind one contract (criterion-wise marks + errors):

- LLMEvaluator: calls Gemini, Ollama, OpenAI, or Anthropic, with a structured
  prompt carrying the rubric, AST evidence and test results, plus
  few-shot examples from faculty overrides (Module 12). The response is
  validated as JSON and clamped to rubric bounds.
- EvidenceEvaluator: deterministic fallback used when no key is set (dev,
  CI, demos). Scores from test pass-rate, structural similarity and AST
  flags. It is labeled "evidence" in results so nobody mistakes it for
  an LLM grade.

Set GRADING_LLM_PROVIDER=gemini|ollama|openai|anthropic|evidence to force a provider.
"""

import json
import math
import os
import urllib.request
import time
from urllib.parse import quote
from typing import Any


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _round_half(value: float) -> float:
    return round(value * 2) / 2


class EvidenceEvaluator:
    """Deterministic rubric scoring from Module 4/5 evidence."""

    name = "evidence"

    def evaluate(
        self,
        *,
        criteria: list[dict[str, Any]],
        static_analysis: dict[str, Any] | None,
        test_summary: dict[str, Any] | None,
        code: str,
    ) -> list[dict[str, Any]]:
        analysis = static_analysis or {}
        pass_rate = (test_summary or {}).get("pass_rate")
        similarity = analysis.get("structural_similarity")
        syntax_ok = analysis.get("syntax_ok", True)
        flags = set(analysis.get("complexity_flags", []))

        evaluations: list[dict[str, Any]] = []
        for criterion in criteria:
            cid = criterion["id"]
            max_marks = float(criterion["max_marks"])
            errors: list[str] = []

            if not syntax_ok:
                fraction = 0.33 if "logic" in cid else 0.0
                errors.append(
                    f"Syntax error at line {(analysis.get('syntax_error') or {}).get('line')}: "
                    f"{(analysis.get('syntax_error') or {}).get('message')}"
                )
                justification = "The code does not run, so correctness cannot be demonstrated."
            elif "syntax" in cid:
                fraction = 1.0
                justification = "Code parses and runs without syntax errors."
            elif "function" in cid:
                fraction = 1.0 if analysis.get("functions") else 0.0
                if not fraction:
                    errors.append("No function definition found — the required function is missing.")
                justification = "Required function definition detected." if fraction else "Required function not found."
            elif "whitelist" in cid or "banned" in cid:
                banned = [t for t in ("eval", "exec", "import os") if t in code]
                fraction = 0.0 if banned else 1.0
                if banned:
                    errors.append(f"Banned term used: {', '.join(banned)}")
                justification = "Whitelist terms used, no banned term." if fraction else "Banned term found."
            elif "correct" in cid:
                if pass_rate is not None:
                    fraction = pass_rate
                else:
                    # No test evidence: cap at half marks and flag for review
                    # (confidence check already marks needs_faculty_review).
                    fraction = min(similarity or 0.0, 0.5)
                    errors.append("No test cases matched this question — correctness needs teacher review.")
                if test_summary and test_summary.get("first_failure"):
                    errors.append(f"Failing test — {test_summary['first_failure']}")
                justification = (
                    f"Passed {test_summary['passed']}/{test_summary['total']} test cases."
                    if test_summary and test_summary.get("total")
                    else "No test cases matched; capped at half marks pending teacher review."
                )
            elif "logic" in cid or "structure" in cid:
                fraction = similarity if similarity is not None else 0.6
                # A different-but-correct implementation (e.g. a loop instead
                # of sum()) must not be punished for differing from the
                # reference: full test pass lifts the logic floor.
                if pass_rate is not None:
                    fraction = max(fraction, pass_rate * 0.95)
                if not analysis.get("has_conditional"):
                    fraction = min(fraction, 0.66)
                    errors.append("No conditional handling detected — edge cases are likely unhandled.")
                if not analysis.get("has_loop") and "sum(" not in code:
                    errors.append("No loop or aggregation detected for a summation task.")
                justification = "Structure compared against the reference solution."
            else:  # code quality / style / other criteria
                fraction = 1.0
                if "unused_variables" in flags:
                    fraction -= 0.25
                    errors.append(
                        f"Unused variable(s): {', '.join(analysis.get('unused_variables', []))}"
                    )
                if "deeply_nested_loops" in flags:
                    fraction -= 0.25
                    errors.append("Deeply nested loops hurt readability and efficiency.")
                if "long_function" in flags:
                    fraction -= 0.25
                    errors.append("Function is long; consider splitting it.")
                justification = "Naming, structure and cleanliness checks from static analysis."

            evaluations.append(
                {
                    "criterion_id": cid,
                    "description": criterion["description"],
                    "marks_awarded": _clamp(
                        _round_half(_clamp(fraction, 0, 1) * max_marks),
                        0,
                        max_marks,
                    ),
                    "max_marks": max_marks,
                    "justification": justification,
                    "errors": errors,
                }
            )
        return evaluations


def build_prompt(
    *,
    question: str,
    criteria: list[dict[str, Any]],
    code: str,
    static_analysis: dict[str, Any] | None,
    test_summary: dict[str, Any] | None,
    few_shot: list[dict[str, Any]] | None = None,
) -> str:
    rubric_lines = "\n".join(
        f"- {c['id']}: {c['description']} (max {c['max_marks']} marks)"
        for c in criteria
    )
    examples = ""
    if few_shot:
        examples = "\n\nFaculty-corrected examples to calibrate against:\n" + json.dumps(
            few_shot, indent=2
        )
    return f"""You are grading a student's coding submission against a rubric.
Use the test-execution and static-analysis evidence; do not contradict it.

Question:
{question}

Rubric:
{rubric_lines}

Student code ({(static_analysis or {}).get("language") or "python"}):
```{(static_analysis or {}).get("language") or "python"}
{code}
```

Static analysis evidence:
{json.dumps(static_analysis, indent=2)}

Test execution evidence:
{json.dumps(test_summary, indent=2)}
{examples}

Respond with JSON only, in exactly this shape:
{{"criterion_evaluations": [{{"criterion_id": "...", "marks_awarded": 0, "justification": "...", "errors": ["..."]}}]}}
Award marks per criterion between 0 and its maximum. Be specific in errors."""


class LLMEvaluator:
    name = "llm"

    def __init__(self, provider: str, api_key: str):
        self.provider = provider
        self.api_key = api_key

    @property
    def model_name(self) -> str:
        model_configuration = {
            "gemini": ("GEMINI_MODEL", "gemini-3.6-flash"),
            "ollama": ("OLLAMA_MODEL", "qwen2.5-coder:7b"),
            "openai": ("OPENAI_MODEL", "gpt-4o-mini"),
            "anthropic": ("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        }
        environment_variable, default = model_configuration.get(
            self.provider, ("ANTHROPIC_MODEL", "claude-sonnet-5-5")
        )
        return os.environ.get(environment_variable, default)

    def _call(self, prompt: str) -> str:
        if self.provider == "gemini":
            model = quote(self.model_name, safe="-_.")
            request = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                data=json.dumps(
                    {
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0,
                            "responseMimeType": "application/json",
                        },
                    }
                ).encode(),
                headers={
                    "x-goog-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = json.load(response)
            return "".join(
                part.get("text", "")
                for part in payload["candidates"][0]["content"]["parts"]
            )
        if self.provider == "ollama":
            base_url = os.environ.get(
                "OLLAMA_BASE_URL", "http://localhost:11434"
            ).rstrip("/")
            request = urllib.request.Request(
                f"{base_url}/api/generate",
                data=json.dumps(
                    {
                        "model": self.model_name,
                        "prompt": prompt,
                        "format": "json",
                        "stream": False,
                        "options": {"temperature": 0},
                    }
                ).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=300) as response:
                payload = json.load(response)
            return payload["response"]
        if self.provider == "openai":
            request = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=json.dumps(
                    {
                        "model": self.model_name,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0,
                        "response_format": {"type": "json_object"},
                    }
                ).encode(),
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
            )
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(request, timeout=60) as response:
                        payload = json.load(response)
                    return payload["choices"][0]["message"]["content"]
                except (OSError, KeyError, json.JSONDecodeError):
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)
        request = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps(
                {
                    "model": self.model_name,
                    "max_tokens": 1500,
                    "temperature": 0,
                    "messages": [{"role": "user", "content": prompt}],
                }
            ).encode(),
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
        )
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    payload = json.load(response)
                break
            except (OSError, KeyError, json.JSONDecodeError):
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
        return "".join(
            block.get("text", "") for block in payload.get("content", [])
        )

    def evaluate(
        self,
        *,
        criteria: list[dict[str, Any]],
        static_analysis: dict[str, Any] | None,
        test_summary: dict[str, Any] | None,
        code: str,
        question: str = "",
        few_shot: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        prompt = build_prompt(
            question=question,
            criteria=criteria,
            code=code,
            static_analysis=static_analysis,
            test_summary=test_summary,
            few_shot=few_shot,
        )
        raw = self._call(prompt)
        parsed = json.loads(raw[raw.find("{") : raw.rfind("}") + 1])
        if not isinstance(parsed, dict):
            raise ValueError("LLM response must be a JSON object")
        response_criteria = parsed.get("criterion_evaluations")
        if not isinstance(response_criteria, list):
            raise ValueError("LLM response must include a criterion_evaluations list")

        by_id = {c["id"]: c for c in criteria}
        if len(by_id) != len(criteria):
            raise ValueError("Rubric criterion IDs must be unique")
        evaluations: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for item in response_criteria:
            if not isinstance(item, dict):
                raise ValueError("Each LLM criterion evaluation must be an object")
            criterion_id = item.get("criterion_id")
            criterion = by_id.get(criterion_id)
            if not criterion:
                raise ValueError("LLM response contains an unknown rubric criterion")
            if criterion_id in seen_ids:
                raise ValueError("LLM response contains a duplicate rubric criterion")
            seen_ids.add(criterion_id)
            if "marks_awarded" not in item:
                raise ValueError("LLM response is missing awarded marks")

            raw_marks = item["marks_awarded"]
            if isinstance(raw_marks, bool) or not isinstance(raw_marks, (int, float)):
                raise ValueError("LLM marks must be numeric")
            try:
                marks_awarded = float(raw_marks)
                max_marks = float(criterion["max_marks"])
            except (TypeError, ValueError, OverflowError, KeyError) as error:
                raise ValueError("LLM marks must be numeric") from error
            if not math.isfinite(marks_awarded) or not math.isfinite(max_marks):
                raise ValueError("LLM marks must be finite numbers")
            if max_marks < 0:
                raise ValueError("Rubric maximum marks cannot be negative")

            errors = item.get("errors", [])
            if not isinstance(errors, list):
                raise ValueError("LLM criterion errors must be a list")
            evaluations.append(
                {
                    "criterion_id": criterion["id"],
                    "description": criterion["description"],
                    "marks_awarded": _clamp(
                        _round_half(_clamp(marks_awarded, 0, max_marks)),
                        0,
                        max_marks,
                    ),
                    "max_marks": max_marks,
                    "justification": str(item.get("justification", "")),
                    "errors": [str(error) for error in errors],
                }
            )
        if seen_ids != set(by_id):
            raise ValueError("LLM response did not cover every rubric criterion")
        return evaluations


def get_evaluator() -> Any:
    forced = os.environ.get("GRADING_LLM_PROVIDER", "").lower()
    if forced == "evidence":
        return EvidenceEvaluator()
    if forced == "ollama":
        return LLMEvaluator("ollama", "")
    if forced == "gemini":
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise ValueError(
                "GRADING_LLM_PROVIDER=gemini requires GEMINI_API_KEY."
            )
        return LLMEvaluator("gemini", key)
    if not forced and os.environ.get("GEMINI_API_KEY"):
        return LLMEvaluator("gemini", os.environ["GEMINI_API_KEY"])
    if forced == "openai" or (not forced and os.environ.get("OPENAI_API_KEY")):
        key = os.environ.get("OPENAI_API_KEY")
        if key:
            return LLMEvaluator("openai", key)
    if forced == "anthropic" or (not forced and os.environ.get("ANTHROPIC_API_KEY")):
        key = os.environ.get("ANTHROPIC_API_KEY")
        if key:
            return LLMEvaluator("anthropic", key)
    return LLMEvaluator("ollama", "")
