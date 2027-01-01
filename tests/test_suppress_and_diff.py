"""Inline ignores, baselines, waivers and the diff command."""
import contextlib
import datetime
import io
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest import cli


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


RISKY = 'm = AutoModel.from_pretrained("org/x", trust_remote_code=True)\n'


def project(folder, code=RISKY):
    (Path(folder) / "a.py").write_text(code, encoding="utf-8")


class SuppressTest(unittest.TestCase):
    def test_an_inline_ignore_on_the_line_or_above(self):
        with tempfile.TemporaryDirectory() as folder:
            project(folder, "# aimanifest: ignore[remote-code,unpinned-model]\n" + RISKY)
            code, out, _ = run("scan", folder, "--fail-on", "medium")
            self.assertEqual(code, 0)
            self.assertIn("Risks left out on purpose: 2 by inline", out)

    def test_an_inline_ignore_for_another_rule_does_not_apply(self):
        with tempfile.TemporaryDirectory() as folder:
            project(folder, RISKY.rstrip() + "  # aimanifest: ignore[floating-model]\n")
            self.assertEqual(run("scan", folder, "--fail-on", "high")[0], 1)

    def test_baseline_leaves_out_known_risks_and_keeps_new_ones(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as other:
            project(folder)
            base = str(Path(other) / "base.json")
            self.assertEqual(run("scan", folder, "--write-baseline", base)[0], 0)
            code, out, _ = run("scan", folder, "--baseline", base, "--fail-on", "medium")
            self.assertEqual(code, 0)
            self.assertIn("by baseline", out)
            project(folder, RISKY + 'n = AutoModel.from_pretrained("org/y", trust_remote_code=True)\n')
            self.assertEqual(run("scan", folder, "--baseline", base, "--fail-on", "medium")[0], 1)

    def test_a_waiver_applies_until_it_expires(self):
        with tempfile.TemporaryDirectory() as folder:
            project(folder)
            waivers = Path(folder) / ".aimanifest.toml"
            waivers.write_text('[[waiver]]\nrule = "remote-code"\nmodel = "org/x"\nreason = "reviewed"\n'
                               'expires = 2099-01-01\n\n[[waiver]]\nrule = "unpinned-model"\nreason = "later"\n'
                               'expires = 2099-01-01\n', encoding="utf-8")
            self.assertEqual(run("scan", folder, "--fail-on", "medium")[0], 0)
            waivers.write_text('[[waiver]]\nrule = "remote-code"\nreason = "old"\nexpires = 2020-01-01\n',
                               encoding="utf-8")
            code, out, _ = run("scan", folder, "--fail-on", "high")
            self.assertEqual(code, 1)
            self.assertIn("expired on 2020-01-01", out)

    def test_a_waiver_without_a_reason_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            project(folder)
            (Path(folder) / ".aimanifest.toml").write_text('[[waiver]]\nrule = "remote-code"\n', encoding="utf-8")
            code, _, err = run("scan", folder)
            self.assertEqual(code, 2)
            self.assertIn("needs a rule and a reason", err)


class DiffTest(unittest.TestCase):
    def test_new_and_gone(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as other:
            project(folder, 'm = "gpt-4o"\nllm = Chat(model="gpt-4o")\n')
            old = str(Path(other) / "old.json")
            run("scan", folder, "--format", "cyclonedx", "-o", old)
            project(folder, RISKY + 'llm = Chat(model="claude-sonnet-4-5")\n')
            new = str(Path(other) / "new.json")
            run("scan", folder, "--format", "cyclonedx", "-o", new)
            code, out, _ = run("diff", old, new)
            self.assertEqual(code, 0)
            self.assertIn("+ model claude-sonnet-4-5", out)
            self.assertIn("- model gpt-4o", out)
            self.assertIn("+ HIGH remote-code", out)
            self.assertEqual(run("diff", old, new, "--fail-on-new")[0], 1)
            self.assertEqual(run("diff", new, new, "--fail-on-new")[0], 0)

    def test_a_file_that_is_not_a_report(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "x.json"
            bad.write_text("{}", encoding="utf-8")
            self.assertEqual(run("diff", str(bad), str(bad))[0], 2)


if __name__ == "__main__":
    unittest.main()
