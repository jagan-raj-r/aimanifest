"""Misses found on stanfordnlp/dspy, an unseen repository: where a name appears, not what it looks like."""
import datetime
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan


def run(code):
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "a.py").write_text(code, encoding="utf-8")
        return scan(Path(folder), today=datetime.date(2026, 12, 7))


def ids(code):
    return sorted(c.id for c in run(code).components)


class CallArgumentTest(unittest.TestCase):
    def test_a_hosted_name_given_straight_to_a_call(self):
        code = ('lm = dspy.LM("openai/gpt-4o")\n'
                'other = dspy.LM("gpt-4o-mini-2024-07-18")\n'
                'e = dspy.Embedder("openai/text-embedding-3-small")\n')
        self.assertEqual(ids(code), ["gpt-4o", "gpt-4o-mini-2024-07-18", "text-embedding-3-small"])

    def test_text_prefixes_and_run_names_given_to_calls_are_not_models(self):
        code = ('RouteRule("o1", "openai")\n'
                'run("gpt-4o_27-01_browseruse")\n'
                'load("someorg/some-model")\n'
                'foo("hello world")\n')
        self.assertEqual(ids(code), [])

    def test_a_name_in_text_or_a_check_is_a_mention_without_warnings(self):
        result = run('print("gpt-4")\nlogger.info("gpt-4")\nx.startswith("gpt-4")\n')
        self.assertEqual([c.id for c in result.components], ["gpt-4"])
        self.assertTrue(all(e.rule.endswith(".reference") for e in result.components[0].evidence))
        self.assertEqual(result.findings, [])

    def test_a_tokenizer_call_raises_no_retirement_warning(self):
        result = run('enc = tiktoken.encoding_for_model("gpt-4")\n')
        self.assertEqual([c.id for c in result.components], ["gpt-4"])
        self.assertEqual(result.findings, [])

    def test_a_real_call_still_raises_the_warning(self):
        result = run('lm = dspy.LM("openai/gpt-4")\n')
        self.assertEqual([f.rule for f in result.findings], ["retired-model"])


class TableTest(unittest.TestCase):
    def test_a_table_of_names_and_limits(self):
        code = 'CEILINGS = (("claude-haiku-4-5", 64000), ("claude-sonnet-4-5", 64000), ("claude", 128000))\n'
        result = run(code)
        self.assertEqual(sorted(c.id for c in result.components), ["claude-haiku-4-5", "claude-sonnet-4-5"])
        self.assertEqual(result.findings, [])  # a table says what exists, not that a model is called

    def test_a_name_that_is_not_in_a_table_is_still_a_mention(self):
        result = run('x = ("gpt-4", 5)\n')
        self.assertEqual([c.id for c in result.components], ["gpt-4"])
        self.assertEqual(result.findings, [])  # it is not a call, so no retirement warning


class SettingNameTest(unittest.TestCase):
    def test_lm_name_is_a_model_setting(self):
        self.assertEqual(ids('student_lm_name = "meta-llama/Llama-3.2-1B-Instruct"\n'),
                         ["meta-llama/Llama-3.2-1B-Instruct"])


if __name__ == "__main__":
    unittest.main()
