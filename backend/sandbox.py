"""Module 5: Sandboxed Execution.

Runs student Python code against test cases and captures pass/fail as
ground-truth evidence for evaluation.

Isolation strategy:
- Preferred: Docker container (--network none, memory/CPU limits,
  read-only filesystem, non-root, dropped capabilities) when a Docker daemon
  is available.
- Fallback (dev machines / CI without Docker): a subprocess in a temp
  directory with CPU/memory rlimits and a hard timeout. The fallback is
  NOT a security boundary against malicious code — it exists so the
  pipeline runs everywhere. Set GRADING_REQUIRE_DOCKER=true in production
  to fail closed rather than use this fallback.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


class SandboxUnavailableError(RuntimeError):
    """Raised when isolated execution is required but Docker cannot run."""


HARNESS = '''
import json, sys, traceback

def run():
    code = open("submission.py").read()
    tests = json.loads(open("tests.json").read())
    namespace = {}
    try:
        exec(compile(code, "submission.py", "exec"), namespace)
    except BaseException:
        print(json.dumps({"load_error": traceback.format_exc(limit=3), "results": []}))
        return
    results = []
    for test in tests:
        try:
            value = eval(test["call"], dict(namespace))
            results.append({"id": test["id"], "value": value, "error": None})
        except BaseException as exc:
            results.append({"id": test["id"], "value": None,
                            "error": f"{type(exc).__name__}: {exc}"})
    print(json.dumps({"load_error": None, "results": results}, default=str))

run()
'''


def _values_match(actual: Any, expected: Any) -> bool:
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return abs(float(actual) - float(expected)) < 1e-6
    return actual == expected or str(actual) == str(expected)


def _run_subprocess(code: str, tests: list[dict[str, Any]], timeout_s: float) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "submission.py").write_text(code)
        (tmp_path / "tests.json").write_text(json.dumps(tests))
        (tmp_path / "harness.py").write_text(HARNESS)

        def limit_resources() -> None:  # pragma: no cover - POSIX only
            try:
                import resource

                resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
                resource.setrlimit(
                    resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024)
                )
            except Exception:
                pass

        started = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, "harness.py"],
                cwd=tmp,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                preexec_fn=limit_resources if sys.platform != "win32" else None,
            )
            elapsed_ms = int((time.monotonic() - started) * 1000)
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            return {"payload": payload, "elapsed_ms": elapsed_ms, "timed_out": False}
        except subprocess.TimeoutExpired:
            return {"payload": None, "elapsed_ms": int(timeout_s * 1000), "timed_out": True}
        except Exception as error:  # harness failure, not student failure
            return {
                "payload": {"load_error": f"sandbox error: {error}", "results": []},
                "elapsed_ms": 0,
                "timed_out": False,
            }


def _run_docker(code: str, tests: list[dict[str, Any]], timeout_s: float) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "submission.py").write_text(code)
        (tmp_path / "tests.json").write_text(json.dumps(tests))
        (tmp_path / "harness.py").write_text(HARNESS)
        started = time.monotonic()
        try:
            proc = subprocess.run(
                [
                    "docker", "run", "--rm",
                    "--network", "none",
                    "--memory", "256m",
                    "--cpus", "0.5",
                    "--pids-limit", "64",
                    "--read-only",
                    "--cap-drop", "ALL",
                    "--security-opt", "no-new-privileges:true",
                    "--user", "65534:65534",
                    "-v", f"{tmp}:/work:ro",
                    "-w", "/work",
                    "python:3.12-slim",
                    "python", "harness.py",
                ],
                capture_output=True,
                text=True,
                timeout=timeout_s + 20,
            )
            elapsed_ms = int((time.monotonic() - started) * 1000)
            if proc.returncode != 0:
                raise SandboxUnavailableError(
                    "Docker sandbox execution failed. Check the Docker daemon "
                    "and the configured Python image."
                )
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            return {"payload": payload, "elapsed_ms": elapsed_ms, "timed_out": False}
        except subprocess.TimeoutExpired:
            return {"payload": None, "elapsed_ms": int(timeout_s * 1000), "timed_out": True}
        except OSError as error:
            raise SandboxUnavailableError(
                "Docker is required for isolated execution, but the Docker "
                "client could not be started."
            ) from error


def docker_available() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(
            ["docker", "info"], capture_output=True, timeout=5
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _docker_is_required() -> bool:
    value = os.environ.get("GRADING_REQUIRE_DOCKER", "false").strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off", ""}:
        return False
    raise ValueError(
        "GRADING_REQUIRE_DOCKER must be set to true or false."
    )


def run_tests(
    code: str,
    test_cases: list[dict[str, Any]],
    timeout_s: float = 10.0,
    use_docker: bool | None = None,
) -> dict[str, Any]:
    """Run test cases against student code. Returns the TestSummary contract."""
    if not test_cases:
        return {
            "passed": 0, "total": 0, "pass_rate": None,
            "first_failure": None, "results": [], "runner": "none",
            "load_error": None,
        }

    if _docker_is_required():
        if not docker_available():
            raise SandboxUnavailableError(
                "Docker is required to run student code safely, but no "
                "reachable Docker daemon was found."
            )
        runner = "docker"
    elif use_docker is not None:
        runner = "docker" if use_docker else "subprocess"
    else:
        runner = "docker" if docker_available() else "subprocess"

    outcome = (
        _run_docker(code, test_cases, timeout_s)
        if runner == "docker"
        else _run_subprocess(code, test_cases, timeout_s)
    )

    if outcome["timed_out"]:
        return {
            "passed": 0, "total": len(test_cases), "pass_rate": 0.0,
            "first_failure": "Execution timed out",
            "results": [], "runner": runner, "load_error": "timeout",
        }

    payload = outcome["payload"] or {}
    by_id = {r["id"]: r for r in payload.get("results", [])}
    results: list[dict[str, Any]] = []
    first_failure: str | None = None
    passed = 0
    for test in test_cases:
        run = by_id.get(test["id"], {"value": None, "error": "not executed"})
        ok = run["error"] is None and _values_match(run["value"], test["expected"])
        if ok:
            passed += 1
        elif first_failure is None:
            detail = run["error"] or f"expected {test['expected']!r}, got {run['value']!r}"
            first_failure = f"{test['id']}: {detail}"
        results.append(
            {
                "id": test["id"],
                "passed": ok,
                "hidden": bool(test.get("hidden")),
                "error": run["error"],
                # Hidden test inputs/expected values are never exposed.
                "expected": None if test.get("hidden") else test["expected"],
                "actual": None if test.get("hidden") else run["value"],
            }
        )

    return {
        "passed": passed,
        "total": len(test_cases),
        "pass_rate": round(passed / len(test_cases), 3),
        "first_failure": first_failure,
        "results": results,
        "runner": runner,
        "load_error": payload.get("load_error"),
        "runtime_ms": outcome["elapsed_ms"],
    }
