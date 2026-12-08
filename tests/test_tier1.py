"""Tier 1: a name that clearly is a hosted model counts wherever it appears, as a mention unless the place
says it is called. Hygiene (encodings, family stems, file and run names) keeps the false positives out."""
import datetime
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan
from aimanifest.detectors import names


def run(code, name="a.py"):
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / name).write_text(code, encoding="utf-8")
        return scan(Path(folder), today=datetime.date(2026, 12, 7))


def notebook(source):
    return json.dumps({"cells": [{"cell_type": "code", "source": source}]})


class StrongTest(unittest.TestCase):
    def test_what_counts_as_strong(self):
        for value, expected in [("gpt-4.1", "gpt-4.1"), ("openai:gpt-4.1", "gpt-4.1"), ("openai/gpt-4o", "gpt-4o"),
                                ("anthropic:claude-opus-4-5", "claude-opus-4-5"), ("claude-fable", "claude-fable")]:
            self.assertEqual(names.strong(value)[1], expected, value)

    def test_what_does_not(self):
        for value in ("o200k_base", "cl100k_base", "gemini-3", "claude-3", "gpt-3", "gpt-4o_27-01_browseruse",
                      "openai:fileid1", "someorg/some-model", "hello world", "gpt-4-prompt.txt", "o1", "x" * 300):
            self.assertIsNone(names.strong(value), value)

    def test_gpt2_is_still_a_model_for_a_loader(self):
        self.assertEqual(names.classify("gpt2", loader=True), ("hf-style", "gpt2"))

    def test_the_provider_colon_form(self):
        self.assertEqual(names.classify("openai:gpt-4.1"), ("openai", "gpt-4.1"))
        self.assertIsNone(names.classify("openai:fileid1"))
        self.assertEqual(names.classify("llama3:latest")[0], "ollama")


class AnywhereTest(unittest.TestCase):
    def test_a_name_in_a_pricing_table_is_listed_without_warnings(self):
        result = run('PRICES = (((("gpt-4.1",), 2.0, 8.0)), (("gpt-4.1-mini",), 0.4, 1.6))\n')
        self.assertEqual(sorted(c.id for c in result.components), ["gpt-4.1", "gpt-4.1-mini"])
        self.assertEqual(result.findings, [])

    def test_an_environment_default_in_the_provider_colon_form(self):
        result = run('model = os.getenv("SMART_LLM", "openai:gpt-4.1")\n')
        self.assertEqual([c.id for c in result.components], ["gpt-4.1"])

    def test_the_same_name_in_a_call_still_warns(self):
        result = run('lm = dspy.LM("openai/gpt-4")\nTABLE = ["gpt-4", "x"]\n')
        self.assertEqual([f.rule for f in result.findings], ["retired-model"])
        self.assertEqual(len(result.findings), 1)  # the table entry is a mention

    def test_docstrings_and_comments_do_not_count(self):
        result = run('"""Uses gpt-4o."""\n# claude-3-opus\ndef f():\n    "gpt-4"\n    return 1\n')
        self.assertEqual(result.components, [])

    def test_encodings_and_family_stems_are_not_models(self):
        result = run('ENCODING_MODEL = "o200k_base"\nFAMILY = "gemini-3"\n')
        self.assertEqual(result.components, [])

    def test_notebook_code_cells_count(self):
        result = run(notebook('x = ("claude-haiku-4-5", 64000)'), "a.ipynb")
        self.assertEqual([c.id for c in result.components], ["claude-haiku-4-5"])


if __name__ == "__main__":
    unittest.main()
