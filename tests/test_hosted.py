import datetime
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.checks import hosted
from aimanifest.core.scanner import scan
from aimanifest.detectors.python import strip_magics
from aimanifest.output import terminal

LIST = {"checked": "2030-01-01", "providers": {"openai": {"models": {
    "gpt-3-old": {"shutdown": "2029-06-01", "replacement": "gpt-3-older"},
    "gpt-3-older": {"shutdown": "2029-01-01", "replacement": "gpt-9"},
    "gpt-4-soon": {"shutdown": "2030-01-11"},
    "gpt-5-later": {"shutdown": "2030-12-01"},
    "gpt-6-moved": {"shutdown": None, "redirect": "gpt-9"},
}}}}


class HostedChecksTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        original = hosted.retirements
        self.addCleanup(setattr, hosted, "retirements", original)
        hosted.retirements = lambda: LIST

    def scan(self, source, today="2030-01-01"):
        (self.root / "a.py").write_text(source, encoding="utf-8")
        return scan(self.root, today=datetime.date.fromisoformat(today))

    def test_retirement_states(self):
        result = self.scan('''
model = "gpt-3-old"
model = "gpt-4-soon"
model = "gpt-5-later"
model = "gpt-6-moved"
model = "gpt-8-fine"
''')
        self.assertEqual({f.model: (f.rule, f.severity) for f in result.findings}, {
            "gpt-3-old": ("retired-model", "high"), "gpt-4-soon": ("deprecated-model", "high"),
            "gpt-5-later": ("deprecated-model", "medium"), "gpt-6-moved": ("redirected-model", "medium")})
        shown = terminal.render(result)
        self.assertIn("gpt-3-old: shut down Jun 1, 2029; use gpt-9", shown)
        self.assertIn("(10 days left)", shown)
        self.assertNotIn("over 90 days old", shown)

    def test_floating_names_and_old_list(self):
        result = self.scan('a = {"model": "claude-3-5-sonnet-latest"}\n', "2030-09-01")
        self.assertEqual([(f.rule, f.model) for f in result.findings],
                         [("floating-model", "claude-3-5-sonnet-latest")])
        self.assertIsNone(result.list_note)  # no model from a listed provider
        self.assertIn("over 90 days old", self.scan('model = "gpt-8-fine"\n', "2030-09-01").list_note)


class NotebookPipTest(unittest.TestCase):
    def test_bare_pip_install_does_not_hide_a_cell(self):
        with tempfile.TemporaryDirectory() as folder:
            cell = {"cell_type": "code", "source": ['pip install -U "thing[openai]"', chr(10), 'model = "gpt-4o"']}
            (Path(folder) / "a.ipynb").write_text(json.dumps({"cells": [cell]}), encoding="utf-8")
            result = scan(Path(folder))
        self.assertEqual([c.id for c in result.components], ["gpt-4o"])
        self.assertEqual(result.skipped, [])


class NotebookLinesTest(unittest.TestCase):
    def test_help_and_bare_commands_are_skipped_but_python_is_kept(self):
        for line in ("model.prompt?", "format_fn??", "?print", "ls ./embeddings/", "cd ../x", "%cd x", "!ls"):
            self.assertEqual(strip_magics(line), "pass", line)
        for line in ('% (name,)', "!= other)", "ls = 1", "cat -1", "x = what", "print('why?')"):
            self.assertEqual(strip_magics(line), line, line)


class ShippedListTest(unittest.TestCase):
    def test_list_loads_and_is_well_formed(self):
        data = hosted.retirements()
        datetime.date.fromisoformat(data["checked"])
        for provider in ("openai", "anthropic", "google"):
            entries = data["providers"][provider]["models"]
            self.assertGreater(len(entries), 10)
            for entry in entries.values():
                if entry["shutdown"]:
                    datetime.date.fromisoformat(entry["shutdown"])


if __name__ == "__main__":
    unittest.main()
