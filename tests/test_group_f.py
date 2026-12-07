"""False results found by the code review: file names, tokenizers, Ollama tags, notebook limits."""
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan
from aimanifest.detectors import names, python


def run(files):
    with tempfile.TemporaryDirectory() as folder:
        for name, text in files.items():
            (Path(folder) / name).write_text(text, encoding="utf-8")
        return scan(Path(folder), today=__import__("datetime").date(2026, 12, 7))


def notebook(*cells):
    return json.dumps({"cells": [{"cell_type": "code", "source": c} for c in cells]})


class NameGuardsTest(unittest.TestCase):
    def test_file_names_and_output_paths_are_not_models(self):
        self.assertIsNone(names.classify("gpt-4-prompt.txt"))
        self.assertIsNone(names.classify("gpt-5/results"))
        self.assertIsNone(names.classify("claude-3-opus/outputs"))
        self.assertIsNone(names.classify("someorg/checkpoints"))
        self.assertEqual(names.classify("gpt-4o")[0], "openai")
        self.assertEqual(names.classify("meta-llama/Llama-3.2-1B")[0], "hf-style")

    def test_in_a_project(self):
        result = run({"a.py": 'model_path = "gpt-4-prompt.txt"\noutput_model = "gpt-5/results"\n'})
        self.assertEqual(result.components, [])


class WarningTest(unittest.TestCase):
    def rules(self, result):
        return sorted((f.rule, f.model) for f in result.findings)

    def test_a_tokenizer_name_is_listed_but_raises_no_retirement_warning(self):
        result = run({"a.py": 'tokenizer = "gpt-4"\nclient.create(tokenizer_name="gpt-4")\n'})
        self.assertEqual([c.id for c in result.components], ["gpt-4"])
        self.assertEqual(result.findings, [])
        self.assertEqual(self.rules(run({"a.py": 'client.create(model="gpt-4")\n'})), [("retired-model", "gpt-4")])

    def test_an_ollama_tag_is_not_a_floating_hosted_model(self):
        self.assertEqual(run({"a.py": 'llm = "llama3:latest"\n'}).findings, [])
        self.assertEqual(self.rules(run({"a.py": 'llm = "claude-sonnet-latest"\n'})),
                         [("floating-model", "claude-sonnet-latest")])

    def test_a_name_held_in_a_variable_is_warned_about_once_where_it_is_written(self):
        code = ('MODEL = "gpt-4"\n'
                "def a():\n    return client.create(model=MODEL)\n"
                "def b():\n    return client.create(model=MODEL)\n")
        result = run({"a.py": code})
        self.assertEqual([(f.rule, f.evidence.line) for f in result.findings], [("retired-model", 1)])
        self.assertEqual(len(result.components[0].evidence), 3)  # every use is still listed


class NotebookTest(unittest.TestCase):
    def test_a_variable_set_in_an_earlier_cell_is_followed(self):
        result = run({"a.ipynb": notebook('m = "org/some-model"',
                                          "from transformers import AutoModel\nAutoModel.from_pretrained(m)")})
        self.assertEqual([c.id for c in result.components], ["org/some-model"])
        self.assertEqual([(f.rule, f.evidence.cell) for f in result.findings], [("unpinned-model", 1)])
        self.assertEqual(result.unresolved, [])

    def test_a_later_cell_that_changes_the_variable_wins(self):
        result = run({"a.ipynb": notebook('m = "org/first"', 'm = input()',
                                          "from transformers import AutoModel\nAutoModel.from_pretrained(m)")})
        self.assertEqual(len(result.unresolved), 1)

    def test_shell_lines_in_a_python_cell_are_scanned_for_downloads(self):
        result = run({"a.ipynb": notebook("!huggingface-cli download org/downloaded-model\n!pip install x\nx = 1")})
        self.assertEqual([c.id for c in result.components], ["org/downloaded-model"])
        self.assertEqual(result.components[0].evidence[0].cell, 0)

    def test_a_percent_line_inside_brackets_is_python_not_a_magic(self):
        source = 'x = (3\n%b)\nmodel = "gpt-4o-mini"\n%matplotlib inline\n'
        self.assertEqual(python.strip_magics(source).split("\n")[1], "%b)")
        self.assertEqual(python.strip_magics(source).split("\n")[3], "pass")
        result = run({"a.ipynb": notebook(source)})
        self.assertEqual([c.id for c in result.components], ["gpt-4o-mini"])
        self.assertEqual(result.skipped, [])


if __name__ == "__main__":
    unittest.main()
