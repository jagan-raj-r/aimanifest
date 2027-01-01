"""Hostile or broken input must never crash the tool, and a crash must never look like a finding."""
import contextlib
import io
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from aimanifest import cli
from aimanifest.core import scanner
from aimanifest.core.scanner import ScanError, scan


def write(root, name, text, binary=False):
    path = Path(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text) if binary else path.write_text(text, encoding="utf-8")
    return path


def notebook(cells):
    return json.dumps({"cells": cells})


class MalformedNotebookTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_cells_of_the_wrong_shape_are_skipped_not_fatal(self):
        good = {"cell_type": "code", "source": 'model = "gpt-4o"'}
        write(self.root, "a.ipynb", notebook([
            {"cell_type": "code", "source": [1, 2]}, {"cell_type": "code", "source": 5},
            1, "x", None, good]))
        result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o"])
        self.assertEqual(len(result.skipped), 1)
        self.assertIn("5 cell(s) could not be parsed", result.skipped[0])
        self.assertNotIn("internal", result.skipped[0])

    def test_documents_that_are_not_notebooks_are_reported(self):
        write(self.root, "a.ipynb", json.dumps([1, 2, 3]))
        write(self.root, "b.ipynb", json.dumps({"cells": {"a": 1}}))
        write(self.root, "c.ipynb", "not json at all")
        result = scan(self.root)
        self.assertEqual(len(result.skipped), 3)
        self.assertTrue(all("internal error" not in s for s in result.skipped), result.skipped)


class HostilePythonTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_a_file_the_parser_cannot_survive_is_skipped(self):
        write(self.root, "deep.py", "x = " + "-" * 100000 + "1\n")
        write(self.root, "ok.py", 'model = "gpt-4o"\n')
        result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o"])
        self.assertEqual(len(result.skipped), 1)
        self.assertTrue(result.skipped[0].startswith("deep.py: "), result.skipped)

    def test_null_bytes_and_bad_encodings(self):
        write(self.root, "nul.py", b"x = 1\x00\nmodel = 'gpt-4o'\n", binary=True)
        write(self.root, "utf16.py", "model = 'gpt-4o'\n".encode("utf-16"), binary=True)
        result = scan(self.root)
        self.assertEqual(len(result.skipped), 2)

    def test_an_unexpected_error_in_one_file_is_recorded_and_the_rest_is_scanned(self):
        write(self.root, "bad.py", 'model = "gpt-4o"\n')
        write(self.root, "ok.yaml", "model: gpt-4o-mini\n")
        with mock.patch.object(scanner.python, "scan_tree", side_effect=RuntimeError("boom")):
            result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o-mini"])
        self.assertEqual(result.skipped, ["bad.py: internal error (RuntimeError); please report this"])

    def test_a_weight_file_that_cannot_be_read_does_not_stop_the_scan(self):
        write(self.root, "m.safetensors", "x")
        write(self.root, "ok.py", 'model = "gpt-4o"\n')
        real = Path.stat

        def stat(self, *args, **kwargs):
            if self.name == "m.safetensors" and kwargs.get("follow_symlinks", True):
                raise PermissionError("denied")
            return real(self, *args, **kwargs)

        with mock.patch.object(Path, "stat", stat):
            result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o"])
        self.assertEqual(result.skipped, ["m.safetensors: PermissionError"])

    def test_an_entry_that_cannot_even_be_inspected_does_not_stop_the_scan(self):
        write(self.root, "locked.py", 'model = "gpt-4o-mini"\n')
        write(self.root, "ok.py", 'model = "gpt-4o"\n')
        real = Path.lstat

        def lstat(self):
            if self.name == "locked.py":
                raise PermissionError("denied")
            return real(self)

        with mock.patch.object(Path, "lstat", lstat):
            result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o"])


class SizeAndSpeedTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_very_long_strings_are_not_tried_as_names(self):
        import time
        from aimanifest.detectors import names
        start = time.perf_counter()
        for value in ("amazon.a" + "-" * 60000 + "!", "models/" + "a-" * 30000 + "!", "groq/" + "a" * 60000):
            self.assertIsNone(names.hosted_provider(value))
            self.assertIsNone(names.unfamiliar(value))
            self.assertIsNone(names.classify(value))
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_a_python_file_over_the_limit_is_skipped_with_the_limit_named(self):
        write(self.root, "big.py", "x = 1\n" + "# pad\n" * 400000)
        write(self.root, "ok.py", 'model = "gpt-4o"\n')
        result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o"])
        self.assertEqual(result.skipped, ["big.py: file larger than 2 MB"])

    def test_results_do_not_depend_on_whether_trees_are_kept(self):
        write(self.root, "consts.py", 'NAME = "gpt-4o"\n')
        write(self.root, "use.py", "from consts import NAME\nclient.create(model=NAME)\n")
        kept = scan(self.root)
        with mock.patch.object(scanner, "KEEP_TREES_BYTES", 0):
            dropped = scan(self.root)
        self.assertEqual([(c.id, [(e.file, e.line) for e in c.evidence]) for c in kept.components],
                         [(c.id, [(e.file, e.line) for e in c.evidence]) for c in dropped.components])
        self.assertTrue(kept.components)

    def test_one_huge_notebook_string_is_refused_without_holding_it_all(self):
        import tracemalloc
        write(self.root, "a.ipynb", '{"cells":[{"cell_type":"code","source":["' + "a" * 30_000_000 + '"]}]}')
        tracemalloc.start()
        result = scan(self.root)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        self.assertEqual(result.skipped, ["a.ipynb: code and text larger than 5 MB"])
        self.assertLess(peak, 40_000_000)

    def test_many_unfamiliar_names_merge_quickly(self):
        import time
        lines = "".join(f'm{i} = dict(model="unk-model-{i}-v1")\n' for i in range(20000))
        write(self.root, "many.py", lines)
        start = time.perf_counter()
        result = scan(self.root)
        self.assertEqual(len(result.components), 20000)
        self.assertLess(time.perf_counter() - start, 20)


class WhatIsReadTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.root = self.base / "project"
        self.outside = self.base / "outside"
        write(self.root, "a.py", 'model = "gpt-4o-mini"\n')
        write(self.outside, "secret.py", 'model = "gpt-4o"\n')

    def link_folder(self, link):
        """A junction on Windows (no privilege needed), a symbolic link elsewhere."""
        import os
        import subprocess
        import sys
        if sys.platform == "win32":
            done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(self.outside)], capture_output=True)
            if done.returncode:
                self.skipTest("cannot make a junction here")
        else:
            os.symlink(self.outside, link)

    def test_a_linked_folder_is_not_followed_and_is_reported(self):
        self.link_folder(self.root / "linked")
        result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o-mini"])
        self.assertEqual(len(result.skipped), 1, result.skipped)
        self.assertTrue(result.skipped[0].startswith("linked: "), result.skipped)
        self.assertIn("not followed", result.skipped[0])

    def test_a_link_back_to_the_project_does_not_make_a_loop(self):
        import subprocess
        import sys
        if sys.platform != "win32":
            self.skipTest("junction test")
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(self.root / "loop"), str(self.root)], capture_output=True)
        if done.returncode:
            self.skipTest("cannot make a junction here")
        self.assertEqual(scan(self.root).files_scanned, 1)

    def test_a_linked_file_is_reported(self):
        import os
        try:
            os.symlink(self.outside / "secret.py", self.root / "b.py")
        except (OSError, NotImplementedError):
            self.skipTest("cannot make a symbolic link here")
        result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o-mini"])
        self.assertEqual(result.skipped, ["b.py: symbolic link, not followed"])

    def test_something_that_is_not_a_regular_file_is_never_opened(self):
        import stat
        real = Path.lstat

        def lstat(path):
            if path.name == "a.py":
                return types.SimpleNamespace(st_mode=stat.S_IFIFO | 0o644, st_file_attributes=0)
            return real(path)

        with mock.patch.object(Path, "lstat", lstat):
            result = scan(self.root)
        self.assertEqual(result.components, [])
        self.assertEqual(result.skipped, ["a.py: not a regular file"])

    def test_an_unreadable_folder_is_reported(self):
        import os
        real = os.scandir

        def scandir(path="."):
            if str(path).endswith("locked"):
                raise PermissionError(13, "denied", str(path))
            return real(path)

        (self.root / "locked").mkdir()
        with mock.patch.object(os, "scandir", scandir):
            result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o-mini"])
        self.assertEqual(len(result.skipped), 1, result.skipped)
        self.assertIn("locked", result.skipped[0])

    def test_folders_skipped_by_name_are_listed_but_git_and_caches_are_not(self):
        for folder in ("node_modules", ".venv", ".git", "__pycache__", "pkg/build"):
            write(self.root, f"{folder}/x.py", 'model = "gpt-4o"\n')
        result = scan(self.root)
        self.assertEqual(sorted(result.ignored_folders), [".venv", "node_modules", "pkg/build"])
        self.assertEqual(result.skipped, [])

    def test_strict_turns_a_skipped_file_into_exit_code_1(self):
        write(self.root, "bad.py", "def (:\n")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            plain = cli.main(["scan", str(self.root)])
            strict = cli.main(["scan", str(self.root), "--strict"])
        self.assertEqual((plain, strict), (0, 1))
        self.assertIn("were not fully read", out.getvalue())

    def test_cyclonedx_lists_what_was_not_read(self):
        write(self.root, "bad.py", "def (:\n")
        write(self.root, "node_modules/x.py", "x = 1\n")
        from aimanifest.output import cyclonedx
        properties = {(p["name"], p["value"]) for p in json.loads(cyclonedx.render(scan(self.root)))["properties"]}
        self.assertIn(("aimanifest:skipped", "bad.py: SyntaxError"), properties)
        self.assertIn(("aimanifest:ignored-folder", "node_modules"), properties)


class OutputTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_a_risk_in_the_first_notebook_cell_keeps_its_cell_number(self):
        from aimanifest.output import cyclonedx
        code = 'm = AutoModel.from_pretrained("org/x", trust_remote_code=True)'
        write(self.root, "a.ipynb", notebook([{"cell_type": "code", "source": code}]))
        document = json.loads(cyclonedx.render(scan(self.root)))
        risks = [json.loads(p["value"]) for c in document["components"] for p in c["properties"]
                 if p["name"] == "aimanifest:risk"]
        self.assertTrue(risks)
        self.assertTrue(all(r["cell"] == 0 for r in risks), risks)

    def test_a_file_name_that_is_not_valid_utf8_is_shown_with_replacement_characters(self):
        from aimanifest.core import files
        from aimanifest.output import cyclonedx
        bad = "d" + chr(0xDCFF) + ".py"
        path = write(self.root, "x.py", 'model = "gpt-4o"\n')
        with mock.patch.object(scanner, "find_files", lambda *a, **k: iter([(path, Path(bad))])):
            result = scan(self.root)
        self.assertEqual(files.readable(bad), "d" + chr(0xFFFD) + ".py")
        self.assertEqual(result.components[0].evidence[0].file, "d" + chr(0xFFFD) + ".py")
        cyclonedx.render(result).encode("utf-8")  # must not fail
        self.assertNotIn(chr(92) + "udcff", cyclonedx.render(result))


class SmallTidyTest(unittest.TestCase):
    def test_where_shows_the_origin_of_a_name_only_when_it_is_elsewhere(self):
        from aimanifest.core.model import Evidence
        self.assertEqual(Evidence("a.py", 3, "r", None, "b.py:1").where(), "a.py:3  [name set at b.py:1]")
        self.assertEqual(Evidence("a.py", 3, "r", None, "a.py:3").where(), "a.py:3")
        self.assertEqual(Evidence("a.ipynb", 3, "r", 2, "a.ipynb:9").where(), "a.ipynb (cell 2, line 3)")

    def test_a_notebook_that_is_not_json_is_reported_once_and_clearly(self):
        with tempfile.TemporaryDirectory() as folder:
            write(folder, "a.ipynb", "{not json")
            self.assertEqual(scan(Path(folder)).skipped, ["a.ipynb: JSONDecodeError"])


class FileTypeTest(unittest.TestCase):
    def test_a_file_of_an_unsupported_type_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            readme = write(folder, "README.md", "model: gpt-4o\n")
            with self.assertRaises(ScanError):
                scan(readme)
            code = write(folder, "a.py", 'model = "gpt-4o"\n')
            self.assertEqual([c.id for c in scan(code).components], ["gpt-4o"])


class CommandLineTest(unittest.TestCase):
    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_an_internal_error_is_exit_code_2_with_a_short_message(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(cli, "scan", side_effect=RuntimeError("boom")):
                code, out, err = self.run_main("scan", folder, "--fail-on", "medium")
        self.assertEqual(code, 2)
        self.assertIn("internal error (RuntimeError: boom)", err)
        self.assertNotIn("Traceback", err)

    def test_interrupt_and_unsupported_file(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(cli, "scan", side_effect=KeyboardInterrupt):
                self.assertEqual(self.run_main("scan", folder)[0], 130)
            readme = write(folder, "README.md", "x")
            code, _, err = self.run_main("scan", str(readme))
        self.assertEqual(code, 2)
        self.assertIn("unsupported file type", err)

    def test_a_reader_that_closes_early_is_not_an_error(self):
        class ClosedPipe(io.StringIO):
            def write(self, text):
                raise BrokenPipeError(32, "Broken pipe")

        with tempfile.TemporaryDirectory() as folder:
            write(folder, "a.py", 'model = "gpt-4"\n')
            err = io.StringIO()
            with contextlib.redirect_stdout(ClosedPipe()), contextlib.redirect_stderr(err):
                code = cli.main(["scan", folder, "--fail-on", "high"])
        self.assertEqual(code, 1)  # the finding still decides the exit code
        self.assertNotIn("Broken pipe", err.getvalue())  # only the reason for the exit code is printed
        self.assertNotIn("Traceback", err.getvalue())

    def test_findings_and_crashes_use_different_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            write(folder, "a.py", 'm = AutoModel.from_pretrained("org/x", trust_remote_code=True)\n')
            self.assertEqual(self.run_main("scan", folder, "--fail-on", "high")[0], 1)
            self.assertEqual(self.run_main("scan", folder)[0], 0)


if __name__ == "__main__":
    unittest.main()
