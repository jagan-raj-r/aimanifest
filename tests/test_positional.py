import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan


class PositionalNameTest(unittest.TestCase):
    def names(self, source):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.py").write_text(source, encoding="utf-8")
            return {c.id: c.provider for c in scan(Path(folder)).components}

    def test_first_argument_of_a_completion_call_is_a_model(self):
        found = self.names('await openai_complete_if_cache("solar-mini", prompt)\n')
        self.assertEqual(found, {"solar-mini": "unknown"})

    def test_an_organisation_name_is_taken_too(self):
        found = self.names('openai_complete_if_cache("nvidia/llama-3.1-nemotron-70b-instruct", prompt)\n')
        self.assertEqual(list(found), ["nvidia/llama-3.1-nemotron-70b-instruct"])

    def test_embedding_calls_count(self):
        self.assertEqual(self.names('embed_text("all-minilm-l6", docs)\n'), {"all-minilm-l6": "unknown"})

    def test_other_calls_and_sentences_do_not(self):
        self.assertEqual(self.names('chat("how-are-you-today")\nprocess("solar-mini")\n'), {})
        self.assertEqual(self.names('complete("write a short poem")\ncomplete("my-prompt")\n'), {})
        self.assertEqual(self.names('count_tokens_complete("some-text-thing")\n'), {})


if __name__ == "__main__":
    unittest.main()
