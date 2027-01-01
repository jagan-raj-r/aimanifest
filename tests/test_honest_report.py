"""The report says what it did not read, and its counts agree with its tables."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from aimanifest import cli
from aimanifest.core.scanner import scan
from aimanifest.output import terminal


def write(folder, name, text):
    path = Path(folder) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class HonestReportTest(unittest.TestCase):
    def test_risk_count_matches_the_table_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            for n in range(3):
                write(folder, f"a{n}.py", 'm = AutoModel.from_pretrained("org/x", trust_remote_code=True)\n')
            result = scan(Path(folder))
        summary = terminal._summary(result)
        self.assertIn("in 6 places", summary)  # two rules, three files each
        self.assertEqual(len(terminal.risk_rows(result.findings)), 2)

    def test_files_in_languages_not_read_are_counted_and_warned_about(self):
        with tempfile.TemporaryDirectory() as folder:
            write(folder, "a.py", "x = 1\n")
            for n in range(3):
                write(folder, f"src/app{n}.ts", "const model = 'gpt-4o'\n")
            write(folder, "src/types.d.ts", "declare const x: number\n")
            result = scan(Path(folder))
            text = terminal.render(result)
        self.assertEqual(result.unread_languages, {"TypeScript": 3})
        self.assertIn("most of the code here is in languages this version does not read", text)
        self.assertIn("TypeScript 3", text)

    def test_an_empty_folder_fails_when_gating(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(run("scan", folder)[0], 0)
            code, out, err = run("scan", folder, "--strict")
            self.assertEqual(code, 1)
            self.assertIn("no file was read", err)
            self.assertEqual(run("scan", folder, "--fail-on", "high")[0], 1)
            self.assertIn("no file was read", out)

    def test_fail_on_says_why(self):
        with tempfile.TemporaryDirectory() as folder:
            write(folder, "a.py", 'm = AutoModel.from_pretrained("org/x", trust_remote_code=True)\n')
            code, _, err = run("scan", folder, "--fail-on", "high")
        self.assertEqual(code, 1)
        self.assertIn("failing (--fail-on high)", err)


if __name__ == "__main__":
    unittest.main()
