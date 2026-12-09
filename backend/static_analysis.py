"""Module 4: Static / Structural Code Analysis.

Parses student Python code with the stdlib `ast` module and reports
structural evidence for the LLM evaluation stage (Module 6):

- syntax validity with error location
- function/class inventory, loops, recursion, conditionals
- simple quality flags (unused variables, deep loop nesting, long functions)
- structural similarity to a reference solution (AST node-type sequences,
  not raw text, so renamed variables still match)

Python only for the MVP; Tree-sitter multi-language support is phase 2.
The output shape is the StaticAnalysis contract shared with the frontend
(see frontend/src/contracts.js on the Member A branch).
"""

import ast
from difflib import SequenceMatcher
from typing import Any

LOOP_NODES = (ast.For, ast.While, ast.AsyncFor)
CONDITIONAL_NODES = (ast.If, ast.IfExp)


def _node_type_sequence(tree: ast.AST) -> list[str]:
    return [type(node).__name__ for node in ast.walk(tree)]


def _max_loop_depth(tree: ast.AST) -> int:
    def depth(node: ast.AST, current: int) -> int:
        best = current
        for child in ast.iter_child_nodes(node):
            child_depth = current + 1 if isinstance(child, LOOP_NODES) else current
            best = max(best, depth(child, child_depth))
        return best

    return depth(tree, 0)


def _function_info(node: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, Any]:
    returns_value = any(
        isinstance(child, ast.Return) and child.value is not None
        for child in ast.walk(node)
    )
    calls_itself = any(
        isinstance(child, ast.Call)
        and isinstance(child.func, ast.Name)
        and child.func.id == node.name
        for child in ast.walk(node)
    )
    return {
        "name": node.name,
        "args": [arg.arg for arg in node.args.args],
        "returns_value": returns_value,
        "is_recursive": calls_itself,
        "line_count": (node.end_lineno or node.lineno) - node.lineno + 1,
    }


def _unused_variables(tree: ast.AST) -> list[str]:
    stored: dict[str, int] = {}
    loaded: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Store):
                stored[node.id] = node.lineno
            elif isinstance(node.ctx, ast.Load):
                loaded.add(node.id)
    return sorted(name for name in stored if name not in loaded and not name.startswith("_"))


def analyze_code(code: str, reference_code: str | None = None) -> dict[str, Any]:
    """Analyze one code block. Never raises on bad student code."""
    result: dict[str, Any] = {
        "syntax_ok": True,
        "syntax_error": None,
        "functions": [],
        "classes": [],
        "imports": [],
        "has_loop": False,
        "loop_count": 0,
        "max_loop_depth": 0,
        "has_recursion": False,
        "has_conditional": False,
        "conditional_count": 0,
        "unused_variables": [],
        "complexity_flags": [],
        "structural_similarity": None,
        "line_count": len([line for line in code.splitlines() if line.strip()]),
    }

    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        result["syntax_ok"] = False
        result["syntax_error"] = {
            "line": error.lineno,
            "message": error.msg,
        }
        result["complexity_flags"].append("syntax_error")
        return result

    functions = [
        _function_info(node)
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    result["functions"] = functions
    result["classes"] = [
        node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
    ]
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
    result["imports"] = imports

    loops = [node for node in ast.walk(tree) if isinstance(node, LOOP_NODES)]
    conditionals = [
        node for node in ast.walk(tree) if isinstance(node, CONDITIONAL_NODES)
    ]
    result["has_loop"] = bool(loops)
    result["loop_count"] = len(loops)
    result["max_loop_depth"] = _max_loop_depth(tree)
    result["has_recursion"] = any(f["is_recursive"] for f in functions)
    result["has_conditional"] = bool(conditionals)
    result["conditional_count"] = len(conditionals)
    result["unused_variables"] = _unused_variables(tree)

    flags: list[str] = []
    if result["max_loop_depth"] >= 3:
        flags.append("deeply_nested_loops")
    if any(f["line_count"] > 50 for f in functions):
        flags.append("long_function")
    if result["unused_variables"]:
        flags.append("unused_variables")
    if not functions:
        flags.append("no_function_defined")
    result["complexity_flags"] = flags

    if reference_code:
        try:
            reference_tree = ast.parse(reference_code)
            similarity = SequenceMatcher(
                None,
                _node_type_sequence(tree),
                _node_type_sequence(reference_tree),
            ).ratio()
            result["structural_similarity"] = round(similarity, 3)
        except SyntaxError:
            result["structural_similarity"] = None

    return result
