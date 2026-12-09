"""Module 4 tests, aligned with the golden fixtures' expected outcomes."""

from static_analysis import analyze_code

REFERENCE = """
def calculate_total(items):
    if not items:
        return 0
    total = sum(items)
    return total * 0.9
"""

CORRECT = """
def calculate_total(items):
    if not items:
        return 0
    total = 0
    for item in items:
        total += item
    return total * 0.9
"""

LOGIC_BUG = """
def calculate_total(items):
    total = 0
    first = items[0]
    for item in items:
        total += item
    return total * 0.9
"""

SYNTAX_ERROR = """
def calculate_total(items)
    total = 0
    return total
"""


def test_correct_code_structure():
    result = analyze_code(CORRECT, REFERENCE)
    assert result["syntax_ok"] is True
    assert result["functions"][0]["name"] == "calculate_total"
    assert result["functions"][0]["args"] == ["items"]
    assert result["has_loop"] is True
    assert result["has_conditional"] is True
    assert result["has_recursion"] is False
    assert result["unused_variables"] == []


def test_logic_bug_flags_unused_variable():
    result = analyze_code(LOGIC_BUG, REFERENCE)
    assert result["syntax_ok"] is True
    assert result["unused_variables"] == ["first"]
    assert "unused_variables" in result["complexity_flags"]


def test_syntax_error_is_reported_not_raised():
    result = analyze_code(SYNTAX_ERROR)
    assert result["syntax_ok"] is False
    assert result["syntax_error"]["line"] == 2
    assert "syntax_error" in result["complexity_flags"]


def test_correct_is_more_similar_than_buggy():
    correct = analyze_code(CORRECT, REFERENCE)["structural_similarity"]
    buggy = analyze_code(LOGIC_BUG, REFERENCE)["structural_similarity"]
    assert correct > buggy


def test_recursion_and_nested_loops():
    code = """
def walk(matrix, depth):
    if depth == 0:
        return walk(matrix, depth - 1)
    for row in matrix:
        for cell in row:
            for value in cell:
                print(value)
"""
    result = analyze_code(code)
    assert result["has_recursion"] is True
    assert result["max_loop_depth"] == 3
    assert "deeply_nested_loops" in result["complexity_flags"]
