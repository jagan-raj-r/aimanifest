import datetime
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.checks import hosted
from aimanifest.core import known
from aimanifest.core.scanner import scan
from aimanifest.detectors.python import strip_magics
from aimanifest.output import terminal

DEPRECATED = {"gpt-3-old": {"shutdown": "2029-06-01", "replacement": "gpt-3-older"},
              "gpt-3-older": {"shutdown": "2029-01-01", "replacement": "gpt-9"},
              "gpt-4-soon": {"shutdown": "2030-01-11"},
              "gpt-5-later": {"shutdown": "2030-12-01"},
              "gpt-6-moved": {"redirect": "gpt-9"}}


def listed():
    """The shipped list, with the models above added as deprecated; only OpenAI has retirement dates, as of 2030-01-01."""
    real = known.data()
    fields = {"provider": "openai", "tier": "lifecycle", "status": "deprecated"}
    return {**real, "checked": {**real["checked"], "retirements": "2030-01-01"},
            "sources": {**real["sources"], "retirements": {"openai": real["sources"]["retirements"]["openai"]}},
            "models": {**real["models"], **{name: {**fields, **found} for name, found in DEPRECATED.items()}}}


class HostedChecksTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        original = known.data
        document = listed()
        self.addCleanup(setattr, known, "data", original)
        known.data = lambda: document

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
        shown = terminal.render(result, plain=True)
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
        data = known.data()
        datetime.date.fromisoformat(data["checked"]["retirements"])
        for provider in ("openai", "anthropic", "google"):
            entries = [r for r in data["models"].values() if r["provider"] == provider and r.get("status")]
            self.assertGreater(len(entries), 10)
            for entry in entries:
                if "shutdown" in entry:
                    datetime.date.fromisoformat(entry["shutdown"])


if __name__ == "__main__":
    unittest.main()
