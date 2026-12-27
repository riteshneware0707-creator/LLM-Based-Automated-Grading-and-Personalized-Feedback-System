"""Module 5: Sandboxed Execution.

Runs student code (Python, C, C++ or Java) against test cases and
captures pass/fail as ground-truth evidence for evaluation.

Test cases come in two shapes, for every language:

- Call tests: ``{"call": "add(2, 3)", "expected": 5}`` -- the call is
  evaluated and its return value compared with ``expected``. For
  C/C++/Java a small harness ``main`` is generated around the student's
  code (a student ``main`` is renamed out of the way), and for Java an
  unqualified call is resolved against the student's class.
- Program tests: ``{"stdin": "2 3\\n", "expected": "5"}`` -- the
  student's own ``main``/script runs with that stdin and its stdout is
  compared with ``expected`` (``expected_output`` is also accepted).

Isolation strategy:
- Preferred: Docker container (--network none, memory/CPU limits,
  read-only filesystem, non-root, dropped capabilities) when a Docker daemon
  is available. Each language uses an image with its toolchain
  (python / gcc / eclipse-temurin JDK).
- Fallback (dev machines / CI without Docker): a subprocess in a temp
  directory with CPU/memory rlimits and a hard timeout, using the local
  gcc/g++/javac when present. The fallback is NOT a security boundary
  against malicious code — it exists so the pipeline runs everywhere.
  Set GRADING_REQUIRE_DOCKER=true in production to fail closed rather
  than use this fallback.
"""

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from languages import detect_language, normalize_language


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
    if isinstance(actual, bool) or isinstance(expected, bool):
        return str(actual).strip().lower() == str(expected).strip().lower()
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return abs(float(actual) - float(expected)) < 1e-6
    if actual == expected:
        return True
    actual_text = str(actual).strip()
    expected_text = str(expected).strip()
    if actual_text == expected_text:
        return True
    # Compiled programs report results as stdout text; parse it back so
    # "135" matches 135.0 and "[1, 2]" matches [1, 2].
    if isinstance(expected, (int, float)):
        try:
            return abs(float(actual_text) - float(expected)) < 1e-6
        except ValueError:
            return False
    if isinstance(expected, (list, dict)):
        for parser in (json.loads, ast.literal_eval):
            try:
                return parser(actual_text) == expected
            except (ValueError, SyntaxError):
                continue
    # Whitespace-insensitive comparison for program stdout.
    return actual_text.split() == expected_text.split()


# ---------------------------------------------------------------------------
# Compiled languages (C, C++, Java)
# ---------------------------------------------------------------------------

_DOCKER_IMAGES = {
    "python": "python:3.12-slim",
    "c": "gcc:13",
    "cpp": "gcc:13",
    "java": "eclipse-temurin:21-jdk",
}

_LOCAL_COMPILERS = {"c": "gcc", "cpp": "g++", "java": "javac"}


def _expected_value(test: dict[str, Any]) -> Any:
    if "expected" in test:
        return test["expected"]
    return test.get("expected_output")


def _test_mode(test: dict[str, Any]) -> str:
    if test.get("call"):
        return "call_stdout" if "expected_output" in test else "call_value"
    return "program"


def _test_stdin(test: dict[str, Any]) -> str:
    value = test.get("stdin", test.get("input", ""))
    return value if isinstance(value, str) else str(value)


def _rename_student_main(code: str) -> tuple[str, bool, bool]:
    """Rename a C/C++ ``main`` definition so a harness main can be added.

    Returns (code, had_main, main_takes_args).
    """
    match = re.search(r"\bmain\s*\(([^)]*)\)\s*\{", code)
    if not match:
        return code, False, False
    renamed = code[: match.start()] + "__student_main__" + code[match.start() + 4 :]
    return renamed, True, bool(match.group(1).strip()) and match.group(1).strip() != "void"


def _c_harness(code: str, tests: list[dict[str, Any]]) -> str:
    renamed, had_main, main_takes_args = _rename_student_main(code)
    cases = []
    for index, test in enumerate(tests):
        if _test_mode(test) == "call_value":
            cases.append(f'        case {index}: PRINT_VALUE({test["call"]}); break;')
        elif _test_mode(test) == "call_stdout":
            cases.append(f'        case {index}: {test["call"]}; break;')
    if had_main:
        student_call = (
            "__student_main__(argc > 1 ? argc - 1 : argc, argc > 1 ? argv + 1 : argv)"
            if main_takes_args
            else "__student_main__()"
        )
        program_branch = f"    return {student_call};"
    else:
        program_branch = (
            '    fprintf(stderr, "no main function found\\n");\n    return 2;'
        )
    return f"""#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
{renamed}
#define PRINT_VALUE(expr) _Generic((expr), \\
    _Bool: printf("%s", (expr) ? "true" : "false"), \\
    char: printf("%c", (expr)), \\
    signed char: printf("%d", (expr)), \\
    unsigned char: printf("%u", (expr)), \\
    short: printf("%d", (expr)), \\
    unsigned short: printf("%u", (expr)), \\
    int: printf("%d", (expr)), \\
    unsigned int: printf("%u", (expr)), \\
    long: printf("%ld", (expr)), \\
    unsigned long: printf("%lu", (expr)), \\
    long long: printf("%lld", (expr)), \\
    unsigned long long: printf("%llu", (expr)), \\
    float: printf("%.10g", (double)(expr)), \\
    double: printf("%.10g", (expr)), \\
    long double: printf("%.10Lg", (expr)), \\
    char *: printf("%s", (expr)), \\
    const char *: printf("%s", (expr)), \\
    default: printf("%d", (int)(expr)))
int main(int argc, char **argv) {{
    if (argc > 1 && strcmp(argv[1], "--program") != 0) {{
        switch (atoi(argv[1])) {{
{chr(10).join(cases)}
        default: fprintf(stderr, "unknown test index\\n"); return 2;
        }}
        return 0;
    }}
{program_branch}
}}
"""


def _cpp_harness(code: str, tests: list[dict[str, Any]]) -> str:
    renamed, had_main, main_takes_args = _rename_student_main(code)
    cases = []
    for index, test in enumerate(tests):
        if _test_mode(test) == "call_value":
            cases.append(
                f'        case {index}: grading_harness::printValue({test["call"]}); break;'
            )
        elif _test_mode(test) == "call_stdout":
            cases.append(f'        case {index}: {test["call"]}; break;')
    if had_main:
        student_call = (
            "__student_main__(argc > 1 ? argc - 1 : argc, argc > 1 ? argv + 1 : argv)"
            if main_takes_args
            else "__student_main__()"
        )
        program_branch = f"    return {student_call};"
    else:
        program_branch = (
            '    std::fprintf(stderr, "no main function found\\n");\n    return 2;'
        )
    return f"""#include <iostream>
#include <string>
#include <vector>
#include <cstdio>
#include <cstdlib>
#include <cstring>
namespace grading_harness {{
inline void printValue(bool value) {{ std::cout << (value ? "true" : "false"); }}
inline void printValue(char value) {{ std::cout << value; }}
inline void printValue(const std::string &value) {{ std::cout << value; }}
inline void printValue(const char *value) {{ std::cout << value; }}
template <typename T>
void printValue(const T &value) {{ std::cout << value; }}
template <typename T>
void printValue(const std::vector<T> &values) {{
    std::cout << "[";
    for (std::size_t i = 0; i < values.size(); ++i) {{
        if (i) std::cout << ", ";
        printValue(values[i]);
    }}
    std::cout << "]";
}}
}}  // namespace grading_harness
{renamed}
int main(int argc, char **argv) {{
    if (argc > 1 && std::strcmp(argv[1], "--program") != 0) {{
        switch (std::atoi(argv[1])) {{
{chr(10).join(cases)}
        default: std::fprintf(stderr, "unknown test index\\n"); return 2;
        }}
        return 0;
    }}
{program_branch}
}}
"""


def _java_class_name(code: str) -> str | None:
    public = re.search(r"\bpublic\s+(?:final\s+|abstract\s+)?class\s+([A-Za-z_]\w*)", code)
    if public:
        return public.group(1)
    any_class = re.search(r"\bclass\s+([A-Za-z_]\w*)", code)
    return any_class.group(1) if any_class else None


def _java_call(call: str, code: str, class_name: str) -> str:
    """Qualify an unqualified Java call against the student's class."""
    match = re.match(r"\s*([A-Za-z_]\w*)\s*\(", call)
    if not match:
        return call
    method = match.group(1)
    declaration = re.search(
        rf"(?P<mods>(?:public|private|protected|static|final|synchronized|\s)+)"
        rf"[\w<>\[\].]+\s+{re.escape(method)}\s*\(",
        code,
    )
    if declaration and "static" in declaration.group("mods"):
        return f"{class_name}.{call.strip()}"
    if declaration:
        return f"new {class_name}().{call.strip()}"
    return call


def _java_sources(
    code: str, tests: list[dict[str, Any]]
) -> tuple[dict[str, str], str]:
    class_name = _java_class_name(code)
    if class_name is None:
        class_name = "Solution"
        student_source = f"public class Solution {{\n{code}\n}}\n"
    else:
        student_source = code
    harness_name = "GradingHarness"
    while harness_name in code:
        harness_name += "X"
    cases = []
    for index, test in enumerate(tests):
        if _test_mode(test) == "call_value":
            call = _java_call(str(test["call"]), code, class_name)
            cases.append(f"            case {index}: printValue({call}); break;")
        elif _test_mode(test) == "call_stdout":
            call = _java_call(str(test["call"]), code, class_name)
            cases.append(f"            case {index}: {call}; break;")
    has_main = bool(re.search(r"\bstatic\s+void\s+main\s*\(", code))
    if has_main:
        program_branch = (
            f"            {class_name}.main(java.util.Arrays.copyOfRange(args, 1, args.length));"
        )
    else:
        program_branch = (
            '            System.err.println("no main method found");\n'
            "            System.exit(2);"
        )
    harness_source = f"""public class {harness_name} {{
    static void printValue(boolean value) {{ System.out.print(value); }}
    static void printValue(byte value) {{ System.out.print(value); }}
    static void printValue(short value) {{ System.out.print(value); }}
    static void printValue(int value) {{ System.out.print(value); }}
    static void printValue(long value) {{ System.out.print(value); }}
    static void printValue(float value) {{ System.out.print(value); }}
    static void printValue(double value) {{ System.out.print(value); }}
    static void printValue(char value) {{ System.out.print(value); }}
    static void printValue(String value) {{ System.out.print(value); }}
    static void printValue(Object value) {{ System.out.print(value); }}
    static void printValue(int[] values) {{ System.out.print(java.util.Arrays.toString(values)); }}
    static void printValue(long[] values) {{ System.out.print(java.util.Arrays.toString(values)); }}
    static void printValue(double[] values) {{ System.out.print(java.util.Arrays.toString(values)); }}
    static void printValue(float[] values) {{ System.out.print(java.util.Arrays.toString(values)); }}
    static void printValue(boolean[] values) {{ System.out.print(java.util.Arrays.toString(values)); }}
    static void printValue(char[] values) {{ System.out.print(java.util.Arrays.toString(values)); }}
    static void printValue(String[] values) {{ System.out.print(java.util.Arrays.toString(values)); }}
    static void printValue(Object[] values) {{ System.out.print(java.util.Arrays.toString(values)); }}

    public static void main(String[] args) throws Exception {{
        if (args.length > 0 && !"--program".equals(args[0])) {{
            switch (Integer.parseInt(args[0])) {{
{chr(10).join(cases)}
            default:
                System.err.println("unknown test index");
                System.exit(2);
            }}
            return;
        }}
{program_branch}
    }}
}}
"""
    return {f"{class_name}.java": student_source, f"{harness_name}.java": harness_source}, harness_name


def _compiled_sources(
    code: str, tests: list[dict[str, Any]], language: str
) -> tuple[dict[str, str], str | None]:
    """Source files to compile, plus the Java harness class if any."""
    has_call_tests = any(_test_mode(test) != "program" for test in tests)
    if language == "c":
        source = _c_harness(code, tests) if has_call_tests else code
        return {"submission.c": source}, None
    if language == "cpp":
        source = _cpp_harness(code, tests) if has_call_tests else code
        return {"submission.cpp": source}, None
    return _java_sources(code, tests)


def _compiled_run_args(test: dict[str, Any], index: int, has_harness: bool) -> list[str]:
    if _test_mode(test) != "program":
        return [str(index)]
    args = [str(arg) for arg in test.get("args", [])]
    return (["--program"] + args) if has_harness else args


def _clean_compile_error(output: str) -> str:
    """Keep the compiler's actual errors, drop harness warnings/paths."""
    error_lines = [
        re.sub(r"^.*?(submission\.\w+|[\w.]+\.java)(:\d+(?::\d+)?)", r"\1\2", line.strip())
        for line in output.splitlines()
        if "error:" in line or "error: " in line
    ]
    if error_lines:
        return "\n".join(error_lines[:5])
    return output.strip()[:2000] or "compilation failed"


def _payload_from_runs(
    tests: list[dict[str, Any]],
    runs: list[dict[str, Any]],
    load_error: str | None = None,
) -> dict[str, Any]:
    results = []
    for test, run in zip(tests, runs):
        results.append(
            {"id": test["id"], "value": run.get("value"), "error": run.get("error")}
        )
    return {"load_error": load_error, "results": results}


def _run_compiled_tests(
    tests: list[dict[str, Any]],
    timeout_s: float,
    execute: Any,
) -> dict[str, Any]:
    """Run each test through ``execute(index, test)`` and build a payload.

    ``execute`` returns (stdout, stderr, returncode, timed_out). A
    returncode of 86 with a ``__COMPILE_ERROR__`` marker means the code
    did not compile; every test then fails with that error.
    """
    runs: list[dict[str, Any]] = []
    started = time.monotonic()
    compile_error: str | None = None
    for index, test in enumerate(tests):
        if compile_error is not None:
            runs.append({"value": None, "error": compile_error})
            continue
        stdout, stderr, returncode, timed_out = execute(index, test)
        if timed_out:
            runs.append({"value": None, "error": "timeout"})
        elif returncode == 86 and "__COMPILE_ERROR__" in stderr:
            compile_error = _clean_compile_error(
                stderr.replace("__COMPILE_ERROR__", "")
            )
            runs.append({"value": None, "error": compile_error})
        elif returncode != 0:
            detail = (
                stderr.strip()[:500]
                or stdout.strip()[:500]
                or f"exit code {returncode}"
            )
            runs.append({"value": stdout.rstrip("\n"), "error": detail})
        else:
            runs.append({"value": stdout.rstrip("\n"), "error": None})
    elapsed_ms = int((time.monotonic() - started) * 1000)
    return {
        "payload": _payload_from_runs(tests, runs, load_error=compile_error),
        "elapsed_ms": elapsed_ms,
        "timed_out": False,
    }


def _limit_resources(memory_mb: int = 512) -> None:  # pragma: no cover - POSIX only
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
        if memory_mb:
            resource.setrlimit(
                resource.RLIMIT_AS,
                (memory_mb * 1024 * 1024, memory_mb * 1024 * 1024),
            )
    except Exception:
        pass


def _run_compiled_subprocess(
    code: str, tests: list[dict[str, Any]], timeout_s: float, language: str
) -> dict[str, Any]:
    compiler = _LOCAL_COMPILERS[language]
    if not shutil.which(compiler):
        error = (
            f"{compiler} is not available on this machine, so {language} "
            "submissions cannot be executed here. Install the toolchain "
            "or run with Docker."
        )
        runs = [{"value": None, "error": error} for _ in tests]
        return {
            "payload": _payload_from_runs(tests, runs, load_error=error),
            "elapsed_ms": 0,
            "timed_out": False,
        }

    sources, harness_class = _compiled_sources(code, tests, language)
    has_harness = language == "java" or any(
        _test_mode(test) != "program" for test in tests
    )
    # Windows can briefly keep a freshly executed .exe open for antivirus or
    # indexing.  Do not turn a completed grading run into an API error merely
    # because the temporary executable cannot be removed immediately.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=sys.platform == "win32") as tmp:
        tmp_path = Path(tmp)
        for name, content in sources.items():
            (tmp_path / name).write_text(content)
        if language == "java":
            classes = tmp_path / "classes"
            classes.mkdir()
            compile_cmd = [
                compiler, "-d", str(classes),
                *[str(tmp_path / name) for name in sources],
            ]
            run_cmd = ["java", "-Xmx256m", "-cp", str(classes), harness_class or ""]
        elif language == "c":
            compile_cmd = [
                compiler, "-std=c17", "-O2", "-o", str(tmp_path / "program"),
                str(tmp_path / "submission.c"), "-lm",
            ]
            run_cmd = [str(tmp_path / "program")]
        else:
            compile_cmd = [
                compiler, "-std=c++17", "-O2", "-o", str(tmp_path / "program"),
                str(tmp_path / "submission.cpp"),
            ]
            run_cmd = [str(tmp_path / "program")]

        try:
            compiled = subprocess.run(
                compile_cmd, capture_output=True, text=True, timeout=60, cwd=tmp
            )
        except subprocess.TimeoutExpired:
            error = "compilation timed out"
            runs = [{"value": None, "error": error} for _ in tests]
            return {
                "payload": _payload_from_runs(tests, runs, load_error=error),
                "elapsed_ms": 0,
                "timed_out": False,
            }
        if compiled.returncode != 0:
            error = _clean_compile_error(compiled.stderr or compiled.stdout)
            runs = [{"value": None, "error": error} for _ in tests]
            return {
                "payload": _payload_from_runs(tests, runs, load_error=error),
                "elapsed_ms": 0,
                "timed_out": False,
            }

        def execute(index: int, test: dict[str, Any]) -> tuple[str, str, int, bool]:
            try:
                proc = subprocess.run(
                    run_cmd + _compiled_run_args(test, index, has_harness),
                    input=_test_stdin(test),
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                    cwd=tmp,
                    env={**os.environ, "HOME": tmp},
                    # The JVM reserves far more virtual memory than it
                    # uses; a 512 MB address-space cap stops it starting.
                    preexec_fn=(
                        # Java: no address-space cap (the JVM reserves >2 GB
                        # virtually); -Xmx256m bounds the real heap.
                        (lambda: _limit_resources(0 if language == "java" else 512))
                        if sys.platform != "win32"
                        else None
                    ),
                )
                return proc.stdout, proc.stderr, proc.returncode, False
            except subprocess.TimeoutExpired as expired:
                return expired.stdout or "", expired.stderr or "", -1, True

        return _run_compiled_tests(tests, timeout_s, execute)


def _run_compiled_docker(
    code: str, tests: list[dict[str, Any]], timeout_s: float, language: str
) -> dict[str, Any]:
    sources, harness_class = _compiled_sources(code, tests, language)
    has_harness = language == "java" or any(
        _test_mode(test) != "program" for test in tests
    )
    if language == "java":
        script = (
            "mkdir -p /tmp/classes && "
            "javac -d /tmp/classes /work/*.java 2>/tmp/compile.log || "
            "{ echo __COMPILE_ERROR__ >&2; cat /tmp/compile.log >&2; exit 86; }; "
            f'exec java -Xmx256m -cp /tmp/classes {harness_class} "$@"'
        )
    elif language == "c":
        script = (
            "gcc -std=c17 -O2 -o /tmp/program /work/submission.c -lm "
            "2>/tmp/compile.log || "
            "{ echo __COMPILE_ERROR__ >&2; cat /tmp/compile.log >&2; exit 86; }; "
            'exec /tmp/program "$@"'
        )
    else:
        script = (
            "g++ -std=c++17 -O2 -o /tmp/program /work/submission.cpp "
            "2>/tmp/compile.log || "
            "{ echo __COMPILE_ERROR__ >&2; cat /tmp/compile.log >&2; exit 86; }; "
            'exec /tmp/program "$@"'
        )

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for name, content in sources.items():
            (tmp_path / name).write_text(content)

        def execute(index: int, test: dict[str, Any]) -> tuple[str, str, int, bool]:
            try:
                proc = subprocess.run(
                    [
                        "docker", "run", "--rm", "-i",
                        "--network", "none",
                        "--memory", "512m",
                        "--cpus", "1",
                        "--pids-limit", "128",
                        "--read-only",
                        "--tmpfs", "/tmp:rw,exec,size=256m",
                        "--cap-drop", "ALL",
                        "--security-opt", "no-new-privileges:true",
                        "--user", "65534:65534",
                        "-v", f"{tmp}:/work:ro",
                        "-w", "/work",
                        _DOCKER_IMAGES[language],
                        "sh", "-c", script, "sh",
                        *_compiled_run_args(test, index, has_harness),
                    ],
                    input=_test_stdin(test),
                    capture_output=True,
                    text=True,
                    timeout=timeout_s + 60,
                )
                return proc.stdout, proc.stderr, proc.returncode, False
            except subprocess.TimeoutExpired as expired:
                return expired.stdout or "", expired.stderr or "", -1, True
            except OSError as error:
                raise SandboxUnavailableError(
                    "Docker is required for isolated execution, but the Docker "
                    "client could not be started."
                ) from error

        return _run_compiled_tests(tests, timeout_s, execute)


def _run_python_subprocess(code: str, tests: list[dict[str, Any]], timeout_s: float) -> dict[str, Any]:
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


def _run_python_docker(code: str, tests: list[dict[str, Any]], timeout_s: float) -> dict[str, Any]:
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


def _merge_python_runs(
    tests: list[dict[str, Any]],
    call_outcome: dict[str, Any] | None,
    program_runs: dict[int, dict[str, Any]],
    elapsed_ms: int,
) -> dict[str, Any]:
    call_results = {}
    load_error = None
    if call_outcome is not None:
        if call_outcome.get("timed_out"):
            load_error = "timeout"
        payload = call_outcome.get("payload") or {}
        load_error = payload.get("load_error") or load_error
        call_results = {r["id"]: r for r in payload.get("results", [])}
    runs: list[dict[str, Any]] = []
    for index, test in enumerate(tests):
        if index in program_runs:
            runs.append(program_runs[index])
        elif test["id"] in call_results:
            result = call_results[test["id"]]
            runs.append({"value": result.get("value"), "error": result.get("error")})
        else:
            runs.append({"value": None, "error": load_error or "not executed"})
    return {
        "payload": _payload_from_runs(tests, runs, load_error=load_error),
        "elapsed_ms": elapsed_ms,
        "timed_out": False,
    }


def _run_python_subprocess_mixed(
    code: str, tests: list[dict[str, Any]], timeout_s: float
) -> dict[str, Any]:
    started = time.monotonic()
    call_tests = [test for test in tests if _test_mode(test) != "program"]
    call_outcome = (
        _run_python_subprocess(code, call_tests, timeout_s) if call_tests else None
    )
    program_runs: dict[int, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "submission.py").write_text(code)
        for index, test in enumerate(tests):
            if _test_mode(test) != "program":
                continue
            try:
                proc = subprocess.run(
                    [sys.executable, "submission.py"]
                    + [str(arg) for arg in test.get("args", [])],
                    input=_test_stdin(test),
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                    cwd=tmp,
                    preexec_fn=_limit_resources if sys.platform != "win32" else None,
                )
                if proc.returncode != 0:
                    detail = proc.stderr.strip()[:500] or f"exit code {proc.returncode}"
                    program_runs[index] = {
                        "value": proc.stdout.rstrip("\n"),
                        "error": detail,
                    }
                else:
                    program_runs[index] = {
                        "value": proc.stdout.rstrip("\n"),
                        "error": None,
                    }
            except subprocess.TimeoutExpired:
                program_runs[index] = {"value": None, "error": "timeout"}
    elapsed_ms = int((time.monotonic() - started) * 1000)
    return _merge_python_runs(tests, call_outcome, program_runs, elapsed_ms)


def _run_python_docker_mixed(
    code: str, tests: list[dict[str, Any]], timeout_s: float
) -> dict[str, Any]:
    started = time.monotonic()
    call_tests = [test for test in tests if _test_mode(test) != "program"]
    call_outcome = (
        _run_python_docker(code, call_tests, timeout_s) if call_tests else None
    )
    program_runs: dict[int, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "submission.py").write_text(code)
        for index, test in enumerate(tests):
            if _test_mode(test) != "program":
                continue
            try:
                proc = subprocess.run(
                    [
                        "docker", "run", "--rm", "-i",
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
                        _DOCKER_IMAGES["python"],
                        "python", "submission.py",
                        *[str(arg) for arg in test.get("args", [])],
                    ],
                    input=_test_stdin(test),
                    capture_output=True,
                    text=True,
                    timeout=timeout_s + 20,
                )
                if proc.returncode != 0:
                    detail = proc.stderr.strip()[:500] or f"exit code {proc.returncode}"
                    program_runs[index] = {
                        "value": proc.stdout.rstrip("\n"),
                        "error": detail,
                    }
                else:
                    program_runs[index] = {
                        "value": proc.stdout.rstrip("\n"),
                        "error": None,
                    }
            except subprocess.TimeoutExpired:
                program_runs[index] = {"value": None, "error": "timeout"}
            except OSError as error:
                raise SandboxUnavailableError(
                    "Docker is required for isolated execution, but the Docker "
                    "client could not be started."
                ) from error
    elapsed_ms = int((time.monotonic() - started) * 1000)
    return _merge_python_runs(tests, call_outcome, program_runs, elapsed_ms)


def _run_subprocess(
    code: str,
    tests: list[dict[str, Any]],
    timeout_s: float,
    language: str = "python",
) -> dict[str, Any]:
    if language in {"c", "cpp", "java"}:
        return _run_compiled_subprocess(code, tests, timeout_s, language)
    if any(_test_mode(test) == "program" for test in tests):
        return _run_python_subprocess_mixed(code, tests, timeout_s)
    return _run_python_subprocess(code, tests, timeout_s)


def _run_docker(
    code: str,
    tests: list[dict[str, Any]],
    timeout_s: float,
    language: str = "python",
) -> dict[str, Any]:
    if language in {"c", "cpp", "java"}:
        return _run_compiled_docker(code, tests, timeout_s, language)
    if any(_test_mode(test) == "program" for test in tests):
        return _run_python_docker_mixed(code, tests, timeout_s)
    return _run_python_docker(code, tests, timeout_s)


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
    language: str | None = None,
) -> dict[str, Any]:
    """Run test cases against student code. Returns the TestSummary contract.

    ``language`` is one of python/c/cpp/java (aliases accepted); when it
    is missing or unrecognized the language is detected from the code.
    """
    resolved = normalize_language(language) or detect_language(code)
    if resolved == "text":
        resolved = "python"
    if not test_cases:
        return {
            "passed": 0, "total": 0, "pass_rate": None,
            "first_failure": None, "results": [], "runner": "none",
            "load_error": None, "language": resolved,
        }

    if _docker_is_required():
        allow_fallback = (
            os.environ.get("GRADING_ALLOW_SUBPROCESS_FALLBACK", "false").strip().lower()
            in {"1", "true", "yes", "on"}
            or bool(os.environ.get("RENDER"))
            or bool(os.environ.get("RENDER_SERVICE_ID"))
        )
        if not docker_available() and not allow_fallback:
            raise SandboxUnavailableError(
                "Docker is required to run student code safely, but no "
                "reachable Docker daemon was found."
            )
        runner = "docker" if docker_available() else "subprocess"
    elif use_docker is not None:
        runner = "docker" if use_docker else "subprocess"
    else:
        runner = "docker" if docker_available() else "subprocess"

    if resolved == "python":
        outcome = (
            _run_docker(code, test_cases, timeout_s)
            if runner == "docker"
            else _run_subprocess(code, test_cases, timeout_s)
        )
    else:
        outcome = (
            _run_docker(code, test_cases, timeout_s, language=resolved)
            if runner == "docker"
            else _run_subprocess(code, test_cases, timeout_s, language=resolved)
        )

    if outcome["timed_out"]:
        return {
            "passed": 0, "total": len(test_cases), "pass_rate": 0.0,
            "first_failure": "Execution timed out",
            "results": [], "runner": runner, "load_error": "timeout",
            "language": resolved,
        }

    payload = outcome["payload"] or {}
    by_id = {r["id"]: r for r in payload.get("results", [])}
    results: list[dict[str, Any]] = []
    first_failure: str | None = None
    passed = 0
    for test in test_cases:
        run = by_id.get(test["id"], {"value": None, "error": "not executed"})
        expected = _expected_value(test)
        ok = run["error"] is None and _values_match(run["value"], expected)
        if ok:
            passed += 1
        elif first_failure is None:
            detail = run["error"] or f"expected {expected!r}, got {run['value']!r}"
            first_failure = f"{test['id']}: {detail}"
        results.append(
            {
                "id": test["id"],
                "passed": ok,
                "hidden": bool(test.get("hidden")),
                "error": run["error"],
                # Hidden test inputs/expected values are never exposed.
                "expected": None if test.get("hidden") else expected,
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
        "language": resolved,
    }
