"""Bugs and slow spots found by the whole-flow code review."""
import contextlib
import datetime
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from aimanifest import cli
from aimanifest.core.scanner import scan
from aimanifest.detectors import python, text
from aimanifest.enrich import huggingface


def run(files):
    with tempfile.TemporaryDirectory() as folder:
        for name, content in files.items():
            (Path(folder) / name).write_text(content, encoding="utf-8")
        return scan(Path(folder), today=datetime.date(2026, 12, 7))


def notebook(*cells):
    return json.dumps({"cells": [{"cell_type": "code", "source": c} for c in cells]})


class ImportLookupTest(unittest.TestCase):
    def test_modules_are_found_by_their_last_part(self):
        modules = python.Modules()
        for name in ("pkg/a.py", "pkg/b/c.py", "other/c.py"):
            modules.add(name, python.parse('X = "gpt-4o"\n'))
        self.assertEqual(modules.find("main.py", "pkg.a", 0)[0], "pkg/a.py")
        self.assertEqual(modules.find("main.py", "b.c", 0)[0], "pkg/b/c.py")
        self.assertIsNone(modules.find("main.py", "c", 0))  # two modules end in "c": not guessed
        self.assertIsNone(modules.find("main.py", "missing", 0))

    def test_many_imports_stay_fast(self):
        modules = python.Modules()
        for number in range(2000):
            modules.add(f"pkg/m{number}.py", python.parse('__version__ = "1.0"\n'))
        start = time.perf_counter()
        for number in range(20000):
            modules.find("main.py", f"nothing.m{number % 5}", 0)
        self.assertLess(time.perf_counter() - start, 2)


class NotebookTest(unittest.TestCase):
    def test_a_risk_in_another_file_does_not_get_the_notebook_cell(self):
        result = run({
            "consts.py": 'MODEL = "gpt-4"\n',
            "nb.ipynb": notebook("from consts import MODEL\nimport openai\n"
                                 "openai.chat.completions.create(model=MODEL)\n"),
        })
        sites = [f.evidence for f in result.findings if f.rule == "retired-model"]
        self.assertEqual([(e.file, e.cell, e.line) for e in sites], [("consts.py", None, 1)])

    def test_an_import_in_an_earlier_cell_is_still_known_later(self):
        result = run({
            "consts.py": 'MODEL = "claude-opus-4-5"\n',
            "nb.ipynb": notebook("from consts import MODEL", "request = dict(model=MODEL)"),
        })
        files = {e.file for c in result.components for e in c.evidence}
        self.assertIn("nb.ipynb", files)


class DepthTest(unittest.TestCase):
    def test_a_long_expression_does_not_hide_the_models_in_its_file(self):
        chain = " + ".join(['"a"'] * 900)
        result = run({"a.py": f'model = "gpt-4o"\nx = {chain}\n'})
        self.assertEqual([c.id for c in result.components], ["gpt-4o"])
        self.assertEqual(result.skipped, [])

    def test_the_recursion_limit_is_put_back(self):
        import sys
        before = sys.getrecursionlimit()
        python.scan_tree(python.parse("x = 1\n"))
        self.assertEqual(sys.getrecursionlimit(), before)


class ShellRegexTest(unittest.TestCase):
    def test_a_long_run_of_dashes_is_fast(self):
        start = time.perf_counter()
        text.scan_shell("-" * 60000 + "\n", "run.sh")
        self.assertLess(time.perf_counter() - start, 2)

    def test_options_are_still_read(self):
        self.assertEqual(text.OPTION.findall("run --model gpt-4o ;"), [("--model", "gpt-4o")])
        self.assertEqual(text.OPTION.findall("run --model=org/name\n"), [("--model", "org/name")])
        self.assertEqual(text.OPTION.findall("a--model gpt-4o"), [])


class CountTest(unittest.TestCase):
    def test_a_file_that_could_not_be_read_is_not_counted_as_scanned(self):
        result = run({"good.py": 'model = "gpt-4o"\n', "bad.py": "def (:\n"})
        self.assertEqual(result.files_scanned, 1)
        self.assertEqual(len(result.skipped), 1)


class OnlineTest(unittest.TestCase):
    def test_ctrl_c_does_not_run_the_waiting_requests(self):
        calls = []

        def ask(name):
            calls.append(name)
            if len(calls) == 1:
                raise KeyboardInterrupt
            time.sleep(0.05)
            return {"status": "not-found"}

        names = [f"org/model{n}" for n in range(100)]
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(KeyboardInterrupt):
                huggingface.lookup(names, ask=ask, path=Path(folder) / "c.json")
        self.assertLess(len(calls), 50)

    def test_hidden_names_are_not_looked_up(self):
        sent = []
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.py").write_text('tokenizer_name = "someorg/some-thing"\nmodel = "gpt-4o"\n', encoding="utf-8")
            with mock.patch.object(huggingface, "lookup",
                                   side_effect=lambda ids, **o: (sent.extend(ids) or ({}, None))):
                with contextlib.redirect_stdout(io.StringIO()):
                    cli.main(["scan", folder, "--online", "--min-confidence", "high"])
        self.assertNotIn("someorg/some-thing", sent)


if __name__ == "__main__":
    unittest.main()
