"""Retrieval must degrade to lexical ranking, never fail grading."""

import sys
import types

import retrieval

ENTRIES = [
    {"id": "q-total-price", "title": "Calculate total with discount",
     "function_name": "total_price", "keywords": ["total_price", "discount"]},
    {"id": "q-other", "title": "Count vowels", "function_name": "count_vowels",
     "keywords": ["vowels"]},
]


def test_chromadb_attribute_error_falls_back_to_lexical(monkeypatch):
    """Regression: tokenizers/onnx mismatch raised AttributeError in upsert
    ('tokenizers.Tokenizer' object has no attribute 'enable_truncation'),
    which escaped retrieve() and failed every PDF in the batch."""

    class BrokenCollection:
        def upsert(self, **kwargs):
            raise AttributeError(
                "'tokenizers.Tokenizer' object has no attribute "
                "'enable_truncation' in upsert."
            )

    class BrokenClient:
        def __init__(self, path=None):
            pass

        def get_or_create_collection(self, name):
            return BrokenCollection()

    fake = types.ModuleType("chromadb")
    fake.PersistentClient = BrokenClient
    monkeypatch.setitem(sys.modules, "chromadb", fake)

    result = retrieval.retrieve("total_price discount", ENTRIES)
    assert [entry["id"] for entry in result] == ["q-total-price"]
