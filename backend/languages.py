"""Supported submission languages and lightweight language detection.

The pipeline currently accepts Python, C, C++ and Java. Detection is
heuristic (it runs on code extracted from a PDF, before any compiler is
involved), so it keys off strong markers first -- ``System.out`` for Java,
``std::``/``<iostream>`` for C++, ``<stdio.h>``/``printf`` for C -- and only
falls back to generic shapes (braces, semicolons, ``def``) when nothing
stronger is present. An explicit language tag from a fenced code block
always wins over detection; see :func:`normalize_language`.
"""

import re

SUPPORTED_LANGUAGES = ("python", "c", "cpp", "java")

_ALIASES = {
    "py": "python",
    "python3": "python",
    "c++": "cpp",
    "cplusplus": "cpp",
    "cxx": "cpp",
    "cc": "cpp",
    "hpp": "cpp",
    "h": "c",
}


def normalize_language(language: str | None) -> str | None:
    """Map a language tag/alias to a supported language, or ``None``."""
    if not language:
        return None
    normalized = language.strip().lower().strip("`")
    normalized = _ALIASES.get(normalized, normalized)
    return normalized if normalized in SUPPORTED_LANGUAGES else None


# Strong markers, checked in order. Java and C++ must come before the
# generic C/Python shapes because e.g. ``class`` and ``import`` appear in
# several languages.
_JAVA_MARKERS = (
    r"\bSystem\s*\.\s*out\s*\.",
    r"\bpublic\s+static\s+void\s+main\s*\(",
    r"^\s*import\s+java\s*\.",
    r"^\s*package\s+[\w.]+\s*;",
    r"\bString\s*\[\s*\]\s*\w+",
    r"\bpublic\s+(?:final\s+|abstract\s+)?class\s+\w+",
    r"\bnew\s+Scanner\s*\(",
    r"@Override\b",
)

_CPP_MARKERS = (
    r"#\s*include\s*<\s*(?:iostream|bits/stdc\+\+\.h|vector|string|algorithm|map|unordered_map|set|queue|stack|utility|memory)\s*>",
    r"\bstd\s*::",
    r"\busing\s+namespace\s+std\b",
    r"\b(?:cout|cin|cerr)\b\s*(?:<<|>>)",
    r"\btemplate\s*<",
    r"\bnullptr\b",
    r"\b(?:vector|unordered_map|map|set|pair|queue|stack)\s*<",
    r"\b(?:public|private|protected)\s*:",
)

_C_MARKERS = (
    r"#\s*include\s*<\s*(?:stdio|stdlib|string|math|ctype|stdbool|limits)\.h\s*>",
    r"\b(?:printf|scanf|fprintf|sprintf|snprintf|puts|putchar|getchar)\s*\(",
    r"\b(?:malloc|calloc|realloc|free)\s*\(",
    r"^\s*(?:typedef\s+)?struct\s+\w+\s*\{",
    r"\bNULL\b",
)


def _matches(patterns: tuple[str, ...], code: str) -> bool:
    return any(re.search(pattern, code, re.MULTILINE) for pattern in patterns)


def detect_language(code: str) -> str:
    """Best-effort language for an extracted code block.

    Returns one of ``python``, ``c``, ``cpp``, ``java`` or ``text`` when the
    block does not look like any supported language.
    """
    if not code.strip():
        return "text"

    if _matches(_JAVA_MARKERS, code):
        return "java"
    if _matches(_CPP_MARKERS, code):
        return "cpp"
    if _matches(_C_MARKERS, code):
        return "c"

    # A class with access modifiers and semicolons, but no Java/C++ marker
    # above, is most likely a Java class written without `public`.
    if re.search(r"\bclass\s+\w+", code) and ";" in code and "{" in code:
        if re.search(r"\b(?:public|private|protected|static|final|void|String|int|double|boolean)\b", code):
            return "java"

    # Typed function/method definitions with braces and semicolons are
    # C-family. Without a stronger marker, plain C is the safer default:
    # C++ and Java code almost always carries one of the markers above.
    if re.search(
        r"^\s*(?:[\w:*&<>]+\s+)+[A-Za-z_]\w*\s*\([^;{}]*\)\s*\{",
        code,
        re.MULTILINE,
    ) and ";" in code:
        return "c"

    if re.search(
        r"^\s*(?:def\s+\w+\s*\(|class\s+\w+\s*(?:\(|:)|import\s+[\w.]+$|"
        r"from\s+[\w.]+\s+import\b|elif\b|print\s*\()",
        code,
        re.MULTILINE,
    ):
        return "python"
    if re.search(r"\b(?:None|True|False|self)\b", code) and ";" not in code:
        return "python"

    return "text"
