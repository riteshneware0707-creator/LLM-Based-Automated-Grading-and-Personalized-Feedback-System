"""Hybrid rubric/reference retrieval.

Uses ChromaDB when installed, with a deterministic token-vector fallback so
local development and CI remain offline-capable.
"""
import math
import os
import re
from collections import Counter
from typing import Any

TOKEN_RE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]+")

def _tokens(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text or "")]

def _cosine(left: Counter[str], right: Counter[str]) -> float:
    common = set(left) & set(right)
    numerator = sum(left[k] * right[k] for k in common)
    denominator = math.sqrt(sum(v * v for v in left.values())) * math.sqrt(sum(v * v for v in right.values()))
    return numerator / denominator if denominator else 0.0

def _lexical_score(query: str, entry: dict[str, Any]) -> float:
    query_tokens = Counter(_tokens(query))
    content = " ".join([entry.get("title", ""), entry.get("function_name", ""), *entry.get("keywords", [])])
    return _cosine(query_tokens, Counter(_tokens(content)))

def retrieve(query: str, entries: list[dict[str, Any]], top_k: int = 1) -> list[dict[str, Any]]:
    """Return ranked entries from a persistent ChromaDB collection.

    ``GRADING_CHROMA_PATH`` controls the on-disk database location and
    ``GRADING_CHROMA_COLLECTION`` controls the collection name. The lexical
    fallback is retained for constrained CI environments.
    """
    if not entries:
        return []
    try:
        import chromadb  # type: ignore
        path = os.environ.get("GRADING_CHROMA_PATH", str(__import__("pathlib").Path(__file__).with_name("chroma_data")))
        collection_name = os.environ.get("GRADING_CHROMA_COLLECTION", "grading-question-bank")
        collection = chromadb.PersistentClient(path=path).get_or_create_collection(collection_name)
        collection.upsert(
            ids=[str(e.get("id", i)) for i, e in enumerate(entries)],
            documents=[" ".join([e.get("title", ""), e.get("function_name", ""), *e.get("keywords", [])]) for e in entries],
        )
        result = collection.query(query_texts=[query], n_results=min(top_k, len(entries)))
        ids = result.get("ids", [[]])[0]
        by_id = {str(e.get("id", i)): e for i, e in enumerate(entries)}
        return [by_id[item] for item in ids if item in by_id]
    except Exception:
        # ChromaDB's bundled embedding stack can fail at runtime with
        # errors outside the usual import/IO set (e.g. AttributeError:
        # 'tokenizers.Tokenizer' object has no attribute
        # 'enable_truncation' in upsert, from a tokenizers/onnx version
        # mismatch on the deploy host). Retrieval is an optimisation,
        # never a reason to fail grading: fall back to lexical ranking.
        ranked = sorted(entries, key=lambda e: _lexical_score(query, e), reverse=True)
        return ranked[:top_k]
