"""Module 4: Static / Structural Code Analysis.

Reports structural evidence for the LLM evaluation stage (Module 6) for
Python, C, C++ and Java submissions:

- syntax validity with error location
- function/class inventory, loops, recursion, conditionals
- simple quality flags (unused variables, deep loop nesting, long functions)
- structural similarity to a reference solution (AST node-type sequences
  for Python, normalized token sequences for C/C++/Java -- not raw text,
  so renamed variables still match)

Python is parsed with the stdlib `ast` module. C/C++/Java use a
lightweight structural pass (comments/strings stripped, bracket balance,
declaration scanning); it is evidence for grading, not a compiler -- the
sandbox compile step (Module 5) is the ground truth for syntax there.
The output shape is the StaticAnalysis contract shared with the frontend.
"""

import ast
import re
from difflib import SequenceMatcher
from typing import Any

from languages import detect_language, normalize_language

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


def _empty_result(code: str, language: str) -> dict[str, Any]:
    return {
        "language": language,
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


def _analyze_python(code: str, reference_code: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "language": "python",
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


# ---------------------------------------------------------------------------
# C / C++ / Java structural analysis
# ---------------------------------------------------------------------------

_C_FAMILY_KEYWORDS = {
    "if", "else", "for", "while", "do", "switch", "case", "default",
    "return", "break", "continue", "class", "struct", "union", "enum",
    "interface", "namespace", "template", "public", "private", "protected",
    "static", "final", "abstract", "virtual", "void", "int", "double",
    "float", "char", "bool", "boolean", "byte", "short", "long", "unsigned",
    "signed", "const", "constexpr", "new", "delete", "this", "super",
    "extends", "implements", "throws", "throw", "try", "catch", "finally",
    "sizeof", "typedef", "using", "auto", "true", "false", "null",
    "nullptr", "NULL",
}


def _strip_comments_and_strings(code: str) -> tuple[str, dict[str, Any] | None]:
    """Blank out comments and string/char literals, preserving layout.

    Returns the stripped code and a syntax-error dict when a comment or
    literal is never terminated.
    """
    out: list[str] = []
    index = 0
    line = 1
    length = len(code)
    while index < length:
        pair = code[index : index + 2]
        char = code[index]
        if pair == "//":
            while index < length and code[index] != "\n":
                out.append(" ")
                index += 1
        elif pair == "/*":
            start_line = line
            out.extend("  ")
            index += 2
            closed = False
            while index < length:
                if code[index : index + 2] == "*/":
                    out.extend("  ")
                    index += 2
                    closed = True
                    break
                if code[index] == "\n":
                    out.append("\n")
                    line += 1
                else:
                    out.append(" ")
                index += 1
            if not closed:
                return "".join(out), {
                    "line": start_line,
                    "message": "unterminated block comment",
                }
        elif char in "\"'":
            quote = char
            start_line = line
            out.append(" ")
            index += 1
            closed = False
            while index < length:
                current = code[index]
                if current == "\\" and index + 1 < length:
                    out.extend("  ")
                    index += 2
                    continue
                if current == quote:
                    out.append(" ")
                    index += 1
                    closed = True
                    break
                if current == "\n":
                    # Java text blocks aside, a raw newline ends the
                    # literal -- and means the student forgot the quote.
                    break
                out.append(" ")
                index += 1
            if not closed:
                kind = "string" if quote == '"' else "character"
                return "".join(out), {
                    "line": start_line,
                    "message": f"unterminated {kind} literal",
                }
        else:
            out.append(char)
            if char == "\n":
                line += 1
            index += 1
    return "".join(out), None


def _bracket_error(stripped: str) -> dict[str, Any] | None:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[tuple[str, int]] = []
    line = 1
    for char in stripped:
        if char == "\n":
            line += 1
        elif char in "([{":
            stack.append((char, line))
        elif char in pairs:
            if not stack or stack[-1][0] != pairs[char]:
                return {"line": line, "message": f"unmatched '{char}'"}
            stack.pop()
    if stack:
        opener, opener_line = stack[-1]
        return {"line": opener_line, "message": f"unclosed '{opener}'"}
    return None


def _matching_brace(stripped: str, open_index: int) -> int:
    depth = 0
    for index in range(open_index, len(stripped)):
        if stripped[index] == "{":
            depth += 1
        elif stripped[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    return len(stripped) - 1


def _arg_names(args_text: str) -> list[str]:
    args_text = args_text.strip()
    if not args_text or args_text == "void":
        return []
    names: list[str] = []
    for arg in args_text.split(","):
        identifiers = re.findall(r"[A-Za-z_]\w*", arg)
        identifiers = [name for name in identifiers if name not in _C_FAMILY_KEYWORDS]
        if identifiers:
            names.append(identifiers[-1])
    return names


def _c_family_functions(stripped: str) -> list[dict[str, Any]]:
    functions: list[dict[str, Any]] = []
    pattern = re.compile(
        r"(?P<name>~?[A-Za-z_]\w*)\s*\((?P<args>[^()]*(?:\([^()]*\)[^()]*)*)\)"
        r"\s*(?:const\s*)?(?:noexcept\s*)?(?:throws\s+[\w,\s]+?)?\{"
    )
    for match in pattern.finditer(stripped):
        name = match.group("name").lstrip("~")
        if name in _C_FAMILY_KEYWORDS:
            continue
        # What precedes the name on its statement distinguishes a
        # definition (a type/modifier, or a class body) from a call
        # (`return add(...) {` never happens, but `= add(...)` does).
        prefix_start = max(
            stripped.rfind(";", 0, match.start()),
            stripped.rfind("{", 0, match.start()),
            stripped.rfind("}", 0, match.start()),
        )
        prefix = stripped[prefix_start + 1 : match.start()].strip()
        if prefix.endswith(("=", ".", "->", "::")) or prefix.split()[-1:] == ["return"]:
            continue
        if not prefix and name != "main":
            # A bare `name(args) {` with nothing before it is a
            # constructor only inside a class; without a class it is
            # most likely a call followed by a block. Keep it when the
            # file declares a class.
            if not re.search(r"\b(?:class|struct)\s+\w+", stripped):
                continue
        open_brace = match.end() - 1
        close_brace = _matching_brace(stripped, open_brace)
        body = stripped[open_brace + 1 : close_brace]
        start_line = stripped.count("\n", 0, match.start()) + 1
        end_line = stripped.count("\n", 0, close_brace) + 1
        functions.append(
            {
                "name": name,
                "args": _arg_names(match.group("args")),
                "returns_value": bool(re.search(r"\breturn\s+[^;\s][^;]*;", body)),
                "is_recursive": bool(
                    re.search(rf"(?<![\w.]){re.escape(name)}\s*\(", body)
                ),
                "line_count": end_line - start_line + 1,
            }
        )
    return functions


def _c_family_max_loop_depth(stripped: str) -> int:
    depth = 0
    best = 0
    pending_loops = 0
    paren_depth = 0
    stack: list[int] = []
    for match in re.finditer(r"\b(?:for|while|do)\b|[{}();]", stripped):
        token = match.group(0)
        if token == "(":
            paren_depth += 1
        elif token == ")":
            paren_depth = max(0, paren_depth - 1)
        elif token in {"for", "while", "do"}:
            pending_loops += 1
            best = max(best, depth + pending_loops)
        elif token == "{":
            stack.append(pending_loops)
            depth += pending_loops
            pending_loops = 0
            best = max(best, depth)
        elif token == "}":
            if stack:
                depth = max(0, depth - stack.pop())
            pending_loops = 0
        elif token == ";" and pending_loops and paren_depth == 0:
            # A loop with a single-statement body, e.g. `for (...) x++;`
            # Semicolons inside a for-header are at paren_depth > 0.
            pending_loops = 0
    return best


def _c_family_unused_variables(stripped: str) -> list[str]:
    declared: list[str] = []
    pattern = re.compile(
        r"^\s*(?:(?:public|private|protected|static|final|const|unsigned|"
        r"signed|long|short|volatile|register)\s+)*"
        r"(?:void|int|double|float|char|bool|boolean|byte|String|auto|"
        r"size_t|[\w:]+(?:\s*<[^;{}]*>)?)\s*[*&]?\s+"
        r"(?P<name>[A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*(?:=[^;]*)?;",
        re.MULTILINE,
    )
    for match in pattern.finditer(stripped):
        name = match.group("name")
        if name not in _C_FAMILY_KEYWORDS:
            declared.append(name)
    unused = []
    for name in declared:
        if len(re.findall(rf"\b{re.escape(name)}\b", stripped)) <= 1:
            unused.append(name)
    return sorted(set(unused))


def _token_sequence(stripped: str) -> list[str]:
    tokens: list[str] = []
    for token in re.findall(r"[A-Za-z_]\w*|\d+(?:\.\d+)?|[^\s\w]", stripped):
        if token in _C_FAMILY_KEYWORDS:
            tokens.append(token)
        elif token[0].isalpha() or token[0] == "_":
            tokens.append("ID")
        elif token[0].isdigit():
            tokens.append("NUM")
        else:
            tokens.append(token)
    return tokens


def _analyze_c_family(
    code: str, language: str, reference_code: str | None = None
) -> dict[str, Any]:
    result = _empty_result(code, language)
    stripped, error = _strip_comments_and_strings(code)
    if error is None:
        error = _bracket_error(stripped)
    if error is not None:
        result["syntax_ok"] = False
        result["syntax_error"] = error
        result["complexity_flags"] = ["syntax_error"]
        return result

    functions = _c_family_functions(stripped)
    result["functions"] = functions
    result["classes"] = re.findall(
        r"\b(?:class|struct|interface|enum)\s+([A-Za-z_]\w*)", stripped
    )
    includes = re.findall(r"#\s*include\s*[<\"]([^>\"]+)[>\"]", code)
    imports = re.findall(r"^\s*import\s+([\w.*]+)\s*;", code, re.MULTILINE)
    result["imports"] = includes + imports

    loop_count = len(re.findall(r"\b(?:for|while)\s*\(", stripped)) + len(
        re.findall(r"\bdo\s*\{", stripped)
    )
    result["has_loop"] = loop_count > 0
    result["loop_count"] = loop_count
    result["max_loop_depth"] = _c_family_max_loop_depth(stripped)
    result["has_recursion"] = any(f["is_recursive"] for f in functions)
    conditional_count = len(re.findall(r"\bif\s*\(", stripped)) + len(
        re.findall(r"\bswitch\s*\(", stripped)
    )
    result["has_conditional"] = conditional_count > 0
    result["conditional_count"] = conditional_count
    result["unused_variables"] = _c_family_unused_variables(stripped)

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
        reference_stripped, reference_error = _strip_comments_and_strings(
            reference_code
        )
        if reference_error is None:
            similarity = SequenceMatcher(
                None,
                _token_sequence(stripped),
                _token_sequence(reference_stripped),
            ).ratio()
            result["structural_similarity"] = round(similarity, 3)

    return result


def analyze_code(
    code: str,
    reference_code: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """Analyze one code block. Never raises on bad student code.

    ``language`` is one of python/c/cpp/java (aliases accepted); when it
    is missing or unrecognized the language is detected from the code.
    """
    resolved = normalize_language(language) or detect_language(code)
    if resolved in {"c", "cpp", "java"}:
        return _analyze_c_family(code, resolved, reference_code)
    # Python, and anything unrecognized (preserving the original
    # behaviour of reporting it as a Python syntax error).
    return _analyze_python(code, reference_code)
