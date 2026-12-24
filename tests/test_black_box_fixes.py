"""Fixes found by testing the released package from the outside."""
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan
from aimanifest.detectors import names, text
from aimanifest.output import terminal

SHA = "0123456789abcdef0123456789abcdef01234567"


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, name, content, mode="w"):
        path = self.root / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path


class EncodingTest(Base):
    def test_utf16_and_utf32_files_are_reported_as_an_unsupported_encoding(self):
        self.write("a.py", 'm = "gpt-4o"\n'.encode("utf-16"))
        self.write("b.yaml", "model: gpt-4o\n".encode("utf-16-le").join([b"\xff\xfe", b""]))
        self.write("c.sh", b"\xff\xfe\x00\x00" + "x".encode("utf-32-le"))
        result = scan(self.root)
        self.assertEqual(result.components, [])
        self.assertEqual(sorted(result.skipped), [
            "a.py: unsupported encoding (UTF-16); save the file as UTF-8",
            "b.yaml: unsupported encoding (UTF-16); save the file as UTF-8",
            "c.sh: unsupported encoding (UTF-32); save the file as UTF-8"])
        self.assertEqual((result.files_scanned, result.files_total), (0, 3))
        self.assertIn("Scanned 0 of 3 files.", terminal.render(result))

    def test_a_utf8_file_with_a_byte_order_mark_and_windows_line_ends_still_reads(self):
        self.write("a.py", b'\xef\xbb\xbfm = "gpt-4o"\r\nn = "claude-3-opus"\r\n')
        result = scan(self.root)
        self.assertEqual(sorted(c.id for c in result.components), ["claude-3-opus", "gpt-4o"])
        self.assertEqual(result.skipped, [])


class FileCountTest(Base):
    def test_one_file_is_not_files(self):
        self.write("a.py", 'm = "gpt-4o"\n')
        self.assertTrue(terminal.render(scan(self.root)).startswith("Scanned 1 file. "))


class UnpinnedDownloadTest(Base):
    def test_download_without_a_revision_is_unpinned(self):
        found = text.unpinned_downloads(
            "huggingface-cli download org/a\n"
            f"huggingface-cli download org/b --revision {SHA}\n"
            "hf download org/c --revision=main\n"
            "hf download org/d\n"
            "huggingface-cli download org/e --repo-type dataset\n"
            "# huggingface-cli download org/f\n"
            "echo huggingface-cli download org/g\n"
            "huggingface-cli download org/h \\\n    --local-dir ./h\n"
            f"huggingface-cli download org/i \\\n    --revision {SHA}\n")
        self.assertEqual(found, [(1, "org/a"), (4, "org/d"), (8, "org/h")])

    def test_it_is_a_risk_in_shell_scripts_and_notebook_cells(self):
        self.write("run.sh", f"huggingface-cli download org/a\nhuggingface-cli download org/b --revision {SHA}\n")
        cell = {"cell_type": "code", "source": ["!huggingface-cli download org/c\n", f"!hf download org/d --revision {SHA}"]}
        self.write("n.ipynb", json.dumps({"cells": [cell]}))
        result = scan(self.root)
        self.assertEqual(sorted((f.rule, f.severity, f.model, f.evidence.file) for f in result.findings),
                         [("unpinned-model", "medium", "org/a", "run.sh"),
                          ("unpinned-model", "medium", "org/c", "n.ipynb")])


class GoogleLabelTest(unittest.TestCase):
    def test_google_slash_gemini_is_the_gemini_api_and_google_slash_gemma_is_hugging_face(self):
        self.assertEqual(names.classify("google/gemini-3.1-flash-lite"), ("google", "gemini-3.1-flash-lite"))
        self.assertEqual(names.classify("google/gemma-2-9b"), ("hf-style", "google/gemma-2-9b"))
        self.assertEqual(names.classify("google/flan-t5-xl"), ("hf-style", "google/flan-t5-xl"))


if __name__ == "__main__":
    unittest.main()
