"""Multi-language support: detection, extraction, Module 4 and Module 5.

Covers Python, C, C++ and Java. Compiled-language execution tests skip
when the local toolchain is missing (CI without gcc/g++/javac); with
Docker available they exercise the subprocess path explicitly via
``use_docker=False`` so results do not depend on a daemon.
"""

import os
import shutil

import pytest

os.environ.setdefault("GRADING_DB_PATH", "/tmp/test-grading-languages.db")
os.environ.setdefault("GRADING_LLM_PROVIDER", "evidence")

from languages import detect_language, normalize_language
from main import extract_code_blocks, extract_question_submissions
from pipeline import grade_extraction
from sandbox import run_tests
from static_analysis import analyze_code

C_CODE = """#include <stdio.h>
int add(int a, int b) {
    int total = a + b;
    return total;
}
int main(void) {
    printf("%d", add(2, 3));
    return 0;
}"""

CPP_CODE = """#include <iostream>
using namespace std;
int add(int a, int b) {
    return a + b;
}
int main() {
    cout << add(2, 3) << endl;
    return 0;
}"""

JAVA_CODE = """public class Main {
    public static int add(int a, int b) {
        return a + b;
    }
    public static void main(String[] args) {
        System.out.println(add(2, 3));
    }
}"""

PYTHON_CODE = """def add(a, b):
    total = a + b
    return total"""


@pytest.mark.parametrize(
    "tag,expected",
    [
        ("py", "python"),
        ("python3", "python"),
        ("c", "c"),
        ("c++", "cpp"),
        ("C++", "cpp"),
        ("cpp", "cpp"),
        ("java", "java"),
        ("javascript", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_language(tag, expected):
    assert normalize_language(tag) == expected


@pytest.mark.parametrize(
    "code,expected",
    [
        (C_CODE, "c"),
        (CPP_CODE, "cpp"),
        (JAVA_CODE, "java"),
        (PYTHON_CODE, "python"),
        ("#include <bits/stdc++.h>\nint main() { std::cout << 1; }", "cpp"),
        ("import java.util.Scanner;\nclass Main { }", "java"),
        ("int factorial(int n) { if (n <= 1) return 1; return n * factorial(n - 1); }", "c"),
        ("The student explained the algorithm in plain English.", "text"),
    ],
)
def test_detect_language(code, expected):
    assert detect_language(code) == expected


@pytest.mark.parametrize(
    "code,language",
    [(C_CODE, "c"), (CPP_CODE, "cpp"), (JAVA_CODE, "java"), (PYTHON_CODE, "python")],
)
def test_extract_unfenced_code(code, language):
    blocks = extract_code_blocks(f"Student Answer:\n{code}", code)
    assert len(blocks) == 1
    assert blocks[0]["language"] == language
    assert blocks[0]["code"] == code


@pytest.mark.parametrize(
    "tag,code,language",
    [
        ("c", C_CODE, "c"),
        ("c++", CPP_CODE, "cpp"),
        ("java", JAVA_CODE, "java"),
        ("", JAVA_CODE, "java"),
    ],
)
def test_extract_fenced_code(tag, code, language):
    fenced = f"```{tag}\n{code}\n```"
    blocks = extract_code_blocks(fenced, fenced)
    assert blocks == [{"language": language, "code": code}]


def test_extract_question_submission_in_java():
    text = (
        "Question 1: Is Even\n"
        "Problem Statement: Determine parity.\n"
        "EVALUATION RUBRIC (10 MARKS)\nCorrectness: 10\n"
        "TEST CASES\n"
        "Visible Case 1: isEven(4) → Expected Output: true\n"
        "Hidden Case 1: isEven(3) → Expected Output: false\n"
        "STUDENT SUBMITTED ANSWER (Q1)\n"
        "public class Main {\n"
        "    public static boolean isEven(int n) {\n"
        "        return n % 2 == 0;\n"
        "    }\n"
        "}"
    )
    questions = extract_question_submissions(text)
    assert len(questions) == 1
    assert questions[0]["language"] == "java"
    assert "isEven" in questions[0]["code"]
    assert questions[0]["test_cases"] == [
        {"id": "visible-1", "call": "isEven(4)", "expected": True, "hidden": False},
        {"id": "hidden-2", "call": "isEven(3)", "expected": False, "hidden": True},
    ]


def test_static_analysis_c():
    code = """#include <stdio.h>
int factorial(int n) {
    int unused = 5;
    if (n <= 1) {
        return 1;
    }
    return n * factorial(n - 1);
}
int main(void) {
    for (int i = 0; i < 3; i++) {
        for (int j = 0; j < 3; j++) {
            for (int k = 0; k < 3; k++) {
                printf("%d", i + j + k);
            }
        }
    }
    return 0;
}"""
    result = analyze_code(code)
    assert result["language"] == "c"
    assert result["syntax_ok"] is True
    assert [f["name"] for f in result["functions"]] == ["factorial", "main"]
    assert result["functions"][0]["args"] == ["n"]
    assert result["has_recursion"] is True
    assert result["has_loop"] is True
    assert result["max_loop_depth"] == 3
    assert "deeply_nested_loops" in result["complexity_flags"]
    assert result["unused_variables"] == ["unused"]
    assert result["imports"] == ["stdio.h"]
    assert analyze_code(code, code)["structural_similarity"] == 1.0


def test_static_analysis_cpp_and_java():
    cpp = analyze_code(CPP_CODE)
    assert cpp["language"] == "cpp"
    assert cpp["syntax_ok"] is True
    assert [f["name"] for f in cpp["functions"]] == ["add", "main"]

    java = analyze_code(JAVA_CODE)
    assert java["language"] == "java"
    assert java["syntax_ok"] is True
    assert java["classes"] == ["Main"]
    assert [f["name"] for f in java["functions"]] == ["add", "main"]
    assert java["functions"][1]["args"] == ["args"]


def test_static_analysis_reports_unbalanced_braces():
    result = analyze_code("public class Main { public static void main(String[] args) { }")
    assert result["language"] == "java"
    assert result["syntax_ok"] is False
    assert "syntax_error" in result["complexity_flags"]


@pytest.mark.skipif(not shutil.which("gcc"), reason="gcc not available")
def test_sandbox_c_call_and_program_tests():
    summary = run_tests(
        C_CODE,
        [
            {"id": "t1", "call": "add(2, 3)", "expected": 5},
            {"id": "t2", "stdin": "", "expected": "5"},
        ],
        use_docker=False,
        language="c",
    )
    assert summary["language"] == "c"
    assert summary["passed"] == 2


@pytest.mark.skipif(not shutil.which("gcc"), reason="gcc not available")
def test_sandbox_c_program_stdin_and_compile_error():
    program = (
        "#include <stdio.h>\n"
        "int main(void) { int a, b; scanf(\"%d %d\", &a, &b); "
        "printf(\"%d\", a + b); return 0; }"
    )
    summary = run_tests(
        program,
        [{"id": "t1", "stdin": "2 3\n", "expected": "5"}],
        use_docker=False,
        language="c",
    )
    assert summary["passed"] == 1

    broken = run_tests(
        "int add(int a, int b) { return a +; }",
        [{"id": "t1", "call": "add(2, 3)", "expected": 5}],
        use_docker=False,
        language="c",
    )
    assert broken["passed"] == 0
    assert "error" in broken["first_failure"]


@pytest.mark.skipif(not shutil.which("g++"), reason="g++ not available")
def test_sandbox_cpp_call_and_program_tests():
    code = """#include <iostream>
#include <vector>
using namespace std;
vector<int> two() { return {1, 2}; }
bool isEven(int n) { return n % 2 == 0; }
int main() {
    int a, b;
    cin >> a >> b;
    cout << a + b;
    return 0;
}"""
    summary = run_tests(
        code,
        [
            {"id": "t1", "call": "two()", "expected": [1, 2]},
            {"id": "t2", "call": "isEven(4)", "expected": True},
            {"id": "t3", "stdin": "4 5\n", "expected": 9},
        ],
        use_docker=False,
        language="cpp",
    )
    assert summary["language"] == "cpp"
    assert summary["passed"] == 3


@pytest.mark.skipif(not shutil.which("javac"), reason="javac not available")
def test_sandbox_java_call_and_program_tests():
    summary = run_tests(
        JAVA_CODE,
        [
            {"id": "t1", "call": "add(2, 3)", "expected": 5},
            {"id": "t2", "stdin": "", "expected": "5"},
        ],
        use_docker=False,
        language="java",
    )
    assert summary["language"] == "java"
    assert summary["passed"] == 2


@pytest.mark.skipif(not shutil.which("javac"), reason="javac not available")
def test_sandbox_java_instance_method_and_bare_method():
    instance_code = """public class Solution {
    public int add(int a, int b) {
        return a + b;
    }
}"""
    summary = run_tests(
        instance_code,
        [{"id": "t1", "call": "add(2, 3)", "expected": 5}],
        use_docker=False,
        language="java",
    )
    assert summary["passed"] == 1

    bare_method = "public static int add(int a, int b) { return a + b; }"
    summary = run_tests(
        bare_method,
        [{"id": "t1", "call": "add(2, 3)", "expected": 5}],
        use_docker=False,
        language="java",
    )
    assert summary["passed"] == 1


def test_sandbox_python_program_stdin():
    summary = run_tests(
        "a, b = map(int, input().split())\nprint(a + b)",
        [{"id": "t1", "stdin": "2 3\n", "expected": "5"}],
        use_docker=False,
        language="python",
    )
    assert summary["passed"] == 1


@pytest.mark.skipif(not shutil.which("g++"), reason="g++ not available")
def test_pipeline_grades_cpp_question():
    extraction = {
        "filename": "fixture.pdf",
        "sections": {"question": "Add two numbers", "rubric": "Correctness: 10",
                     "answer_key": "", "student_answer": CPP_CODE},
        "code_blocks": [{"language": "cpp", "code": CPP_CODE}],
        "questions": [
            {
                "id": "q1",
                "title": "Add",
                "question": "Write add(a, b)",
                "rubric": "Correctness: 10",
                "student_answer": CPP_CODE,
                "code": CPP_CODE,
                "language": "cpp",
                "reference_code": None,
                "test_cases": [
                    {"id": "case-1", "call": "add(2, 3)", "expected": 5}
                ],
            }
        ],
    }
    grade = grade_extraction(extraction)
    assert grade["language"] == "cpp"
    assert grade["test_summary"]["passed"] == 1
    assert grade["total_score"] == 10
