"""Generate sample submission PDFs for testing the grading pipeline.

Run with the backend virtualenv (needs PyMuPDF):
    cd backend && python ../samples/generate_samples.py

Writes:
    samples/sample-calculate-total.pdf  -> expected grade 10/10
    samples/sample-factorial.pdf        -> expected grade 8.5/10
        (hidden factorial(0) test fails: base case checks n == 1)
    samples/sample-factorial-c.pdf      -> expected grade 10/10
    samples/sample-factorial-cpp.pdf    -> expected grade 10/10
    samples/sample-factorial-java.pdf   -> expected grade 10/10
        (C/C++/Java samples leave the student code unfenced, like an
        exam answer, so extraction and language detection are exercised;
        execution needs gcc/g++/javac locally or Docker)
"""

from pathlib import Path

import fitz

OUT = Path(__file__).resolve().parent


def build(filename, question, rubric_lines, answer_key, student_code, explanation,
          language="python", fence_student=True):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4
    width, margin = 595, 56
    y = 64

    def text(s, size=11, bold=False, color=(0.12, 0.10, 0.08), dy=16, font=None):
        nonlocal y
        page.insert_text((margin, y), s, fontsize=size,
                         fontname=font or ("hebo" if bold else "helv"), color=color)
        y += dy

    def wrap(s, size=11, dy=15):
        nonlocal y
        words, line = s.split(), ""
        for w in words:
            if fitz.get_text_length(line + " " + w, fontname="helv", fontsize=size) > width - 2 * margin:
                page.insert_text((margin, y), line, fontsize=size, fontname="helv")
                y += dy
                line = w
            else:
                line = (line + " " + w).strip()
        if line:
            page.insert_text((margin, y), line, fontsize=size, fontname="helv")
            y += dy

    def heading(s):
        nonlocal y
        y += 8
        text(s, size=13, bold=True, color=(0.61, 0.42, 0.19), dy=18)

    text("Programming Assignment Submission", size=18, bold=True, dy=24)
    text("Course: CSE1001  |  Problem Solving and Programming", size=10.5, dy=15)
    text("Student: Sample Student   |   Reg. No: 25BCE1042   |   Slot: L31+L32", size=10.5, dy=15)
    page.draw_line((margin, y - 6), (width - margin, y - 6), color=(0.61, 0.42, 0.19), width=1.2)
    y += 10

    heading("Question")
    wrap(question)
    y += 4

    heading("Rubric")
    for line in rubric_lines:
        text(line, dy=16)

    heading("Answer Key")
    for line in [f"```{language}", *answer_key, "```"]:
        text(line, size=10.5, dy=14, font="cour")
    y += 4

    heading("Student Answer")
    student_lines = (
        [f"```{language}", *student_code, "```"] if fence_student else student_code
    )
    for line in student_lines:
        text(line, size=10.5, dy=14, font="cour")
    y += 6
    wrap(explanation)

    doc.save(OUT / filename)
    print("wrote", OUT / filename)


RUBRIC_TAIL = [
    "Correctness: 5 marks - all test cases produce the expected output",
]

build(
    "sample-calculate-total.pdf",
    "Write a Python function calculate_total(items) that takes a list of item "
    "prices and returns the total bill amount after applying a 10% discount. "
    "If the list is empty, the total should be 0. Round the final amount to "
    "two decimal places.",
    RUBRIC_TAIL + [
        "Logic and structure: 3 marks - correct loop logic with an edge-case guard for empty input",
        "Code quality: 2 marks - clear naming, no unused variables, readable structure",
    ],
    [
        "def calculate_total(items):",
        "    if not items:",
        "        return 0",
        "    total = 0",
        "    for price in items:",
        "        total += price",
        "    return round(total * 0.9, 2)",
    ],
    [
        "def calculate_total(items):",
        "    if len(items) == 0:",
        "        return 0",
        "    subtotal = sum(items)",
        "    discounted = subtotal - (subtotal * 10 / 100)",
        "    return round(discounted, 2)",
    ],
    "Explanation: I first check for an empty list and return 0. Otherwise I "
    "add up all the prices, subtract 10 percent as discount, and round the "
    "result to two decimal places.",
)

build(
    "sample-factorial.pdf",
    "Write a Python function factorial(n) that returns the factorial of a "
    "non-negative integer n. The factorial of n is the product of all "
    "positive integers less than or equal to n. By definition, factorial(0) "
    "= 1. Your solution must handle n = 0 correctly and work for values of "
    "n up to 10.",
    RUBRIC_TAIL + [
        "Logic and structure: 3 marks - correct recursive logic with a proper base case",
        "Code quality: 2 marks - clear naming, no unused variables, readable structure",
    ],
    [
        "def factorial(n):",
        "    if n == 0:",
        "        return 1",
        "    return n * factorial(n - 1)",
    ],
    [
        "def factorial(n):",
        "    if n == 1:",
        "        return 1",
        "    result = n * factorial(n - 1)",
        "    return result",
    ],
    "Explanation: I used recursion. The base case returns 1 when n reaches "
    "1, and each call multiplies n by the factorial of n - 1 until the base "
    "case is reached.",
)


FACTORIAL_QUESTION = (
    "Write a {language} function factorial(n) that returns the factorial "
    "of a non-negative integer n. The factorial of n is the product of "
    "all positive integers less than or equal to n. By definition, "
    "factorial(0) = 1. Your solution must handle n = 0 correctly and "
    "work for values of n up to 10."
)
FACTORIAL_RUBRIC = RUBRIC_TAIL + [
    "Logic and structure: 3 marks - correct recursive logic with a proper base case",
    "Code quality: 2 marks - clear naming, no unused variables, readable structure",
]
FACTORIAL_EXPLANATION = (
    "Explanation: I used recursion. The base case returns 1 when n is 0 "
    "or 1, and each call multiplies n by the factorial of n - 1 until "
    "the base case is reached."
)

build(
    "sample-factorial-c.pdf",
    FACTORIAL_QUESTION.format(language="C"),
    FACTORIAL_RUBRIC,
    [
        "int factorial(int n) {",
        "    if (n <= 1) {",
        "        return 1;",
        "    }",
        "    return n * factorial(n - 1);",
        "}",
    ],
    [
        "#include <stdio.h>",
        "",
        "int factorial(int n) {",
        "    if (n <= 1) {",
        "        return 1;",
        "    }",
        "    return n * factorial(n - 1);",
        "}",
        "",
        "int main(void) {",
        '    printf("%d\\n", factorial(5));',
        "    return 0;",
        "}",
    ],
    FACTORIAL_EXPLANATION,
    language="c",
    fence_student=False,
)

build(
    "sample-factorial-cpp.pdf",
    FACTORIAL_QUESTION.format(language="C++"),
    FACTORIAL_RUBRIC,
    [
        "int factorial(int n) {",
        "    if (n <= 1) {",
        "        return 1;",
        "    }",
        "    return n * factorial(n - 1);",
        "}",
    ],
    [
        "#include <iostream>",
        "using namespace std;",
        "",
        "int factorial(int n) {",
        "    if (n <= 1) {",
        "        return 1;",
        "    }",
        "    return n * factorial(n - 1);",
        "}",
        "",
        "int main() {",
        "    cout << factorial(5) << endl;",
        "    return 0;",
        "}",
    ],
    FACTORIAL_EXPLANATION,
    language="cpp",
    fence_student=False,
)

build(
    "sample-factorial-java.pdf",
    FACTORIAL_QUESTION.format(language="Java"),
    FACTORIAL_RUBRIC,
    [
        "public class Main {",
        "    public static int factorial(int n) {",
        "        if (n <= 1) {",
        "            return 1;",
        "        }",
        "        return n * factorial(n - 1);",
        "    }",
        "}",
    ],
    [
        "public class Main {",
        "    public static int factorial(int n) {",
        "        if (n <= 1) {",
        "            return 1;",
        "        }",
        "        return n * factorial(n - 1);",
        "    }",
        "",
        "    public static void main(String[] args) {",
        "        System.out.println(factorial(5));",
        "    }",
        "}",
    ],
    FACTORIAL_EXPLANATION,
    language="java",
    fence_student=False,
)
