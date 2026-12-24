"""The report for people: table layout, widths, color and the command-line options that control them."""
import contextlib
import dataclasses
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aimanifest import cli
from aimanifest.core.scanner import scan
from aimanifest.output import table, terminal

SOURCE = '''
import os
from transformers import AutoModel
a = AutoModel.from_pretrained("org/unpinned-model")
b = {"model": "gpt-3-old"}
c = {"model": "claude-3-5-sonnet-latest"}
'''


def strip(text: str) -> str:
    return "".join(part.split("m", 1)[-1] if i else part for i, part in enumerate(text.split("\x1b[")))


class TableTest(unittest.TestCase):
    def test_a_table_fits_its_width_and_wraps_text(self):
        rows = [["name-one", "a/very/long/path/to/a/file.py:12 (+3 more)"], ["two", "short.py:1"]]
        for width in (80, 40, 30):
            lines = table.draw(["Name", "Found in"], rows, width=width, boxes=False, color=False, floors=[None, 12])
            self.assertTrue(all(len(line) <= width for line in lines), width)
            self.assertEqual(len({len(line) for line in lines}), 1)  # a rectangle
        self.assertIsNone(table.draw(["Name", "Found in"], rows, width=20, boxes=False, color=False,
                                     floors=[None, 12]))  # the first column alone is too wide to leave room

    def test_long_paths_are_cut_after_a_slash_or_before_the_line_number(self):
        lines = table.draw(["Found in"], [["examples/open_deep_research/scripts/visual_qa.py:31"]], width=34,
                           boxes=False, color=False, floors=[10])
        self.assertIn("| examples/open_deep_research/ ", lines[3] + " ")
        lines = table.draw(["Found in"], [["agent_from_any_llm.py:35"]], width=26, boxes=False, color=False,
                           floors=[10])
        self.assertEqual([l.strip("| ").strip() for l in lines[3:5]], ["agent_from_any_llm.py", ":35"])

    def test_wide_characters_count_twice(self):
        lines = table.draw(["Name"], [["模型模型"], ["abcdefgh"]], width=40, boxes=False, color=False, floors=[None])
        self.assertEqual({table.span(line) for line in lines}, {table.span(lines[0])})

    def test_box_lines_and_color(self):
        boxed = table.draw(["A"], [[("x", "red")]], width=40, boxes=True, color=False, floors=[None])
        self.assertTrue(boxed[0].startswith("┌") and boxed[-1].startswith("└"))
        self.assertNotIn("\x1b", "".join(boxed))
        coloured = table.draw(["A"], [[("x", "red")]], width=40, boxes=True, color=True, floors=[None])
        self.assertIn("\x1b[31mx\x1b[0m", "".join(coloured))
        self.assertEqual([strip(l) for l in coloured], boxed)

    def test_screen_picks_the_layout_from_the_stream(self):
        class Stream:
            def __init__(self, tty, encoding="utf-8"):
                self.tty, self.encoding = tty, encoding

            def isatty(self):
                return self.tty

        self.assertEqual(table.screen(Stream(False)), (table.NOT_A_TERMINAL, False, False))  # a pipe or a file
        self.assertEqual(table.screen(None), (table.NOT_A_TERMINAL, False, False))
        with mock.patch.dict(os.environ, {"TERM": "xterm"}, clear=False), mock.patch.object(table, "_ansi", return_value=True):
            os.environ.pop("NO_COLOR", None)
            self.assertEqual(table.screen(Stream(True))[1:], (True, True))
            self.assertEqual(table.screen(Stream(True, "cp1252"))[1:], (False, True))  # no box characters there
            with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
                self.assertEqual(table.screen(Stream(True))[1:], (True, False))
            with mock.patch.dict(os.environ, {"TERM": "dumb"}):
                self.assertEqual(table.screen(Stream(True))[1:], (True, False))


class ReportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "a.py").write_text(SOURCE, encoding="utf-8")
        self.result = scan(self.root)

    def test_the_summary_counts_and_counts_risks_by_level(self):
        first = terminal.render(self.result).splitlines()[0]
        self.assertTrue(first.startswith("Scanned 1 file. Found 3 models, 0 weight files and "), first)
        self.assertRegex(first, r"\d+ risks? \(.*(high|medium).*\)\.$")
        one = dataclasses.replace(self.result, components=self.result.components[:1], findings=[], files_scanned=1)
        self.assertIn("Found 1 model, 0 weight files and 0 risks.", terminal.render(one).splitlines()[0])

    def test_files_that_could_not_be_read_are_not_counted_as_scanned(self):
        partial = dataclasses.replace(self.result, files_scanned=0, files_total=1)
        self.assertIn("Scanned 0 of 1 files.", terminal.render(partial))
        self.assertIn("Scanned 1 file.", terminal.render(dataclasses.replace(self.result, files_total=1)))

    def test_piped_output_is_an_ascii_table(self):
        shown = terminal.render(self.result)
        self.assertTrue(shown.isascii())
        self.assertNotIn("\x1b", shown)
        for title in ("MODELS", "RISKS", "| Model", "| Provider", "| Confidence", "| Use", "| Found in",
                      "| Severity", "| Rule", "| What to do"):
            self.assertIn(title, shown)
        self.assertIn("Use -v for every location and a key", shown)

    def test_hf_style_is_shown_as_huggingface_but_kept_in_the_data(self):
        shown = terminal.render(self.result)
        self.assertIn("huggingface", shown)
        self.assertNotIn("hf-style", shown)
        self.assertEqual({c.provider for c in self.result.components if c.id == "org/unpinned-model"}, {"hf-style"})

    def test_box_lines_on_a_terminal_and_color_only_when_asked(self):
        boxed = terminal.render(self.result, boxes=True)
        self.assertIn("┌", boxed)
        self.assertNotIn("\x1b", boxed)
        coloured = terminal.render(self.result, boxes=True, color=True)
        self.assertIn("\x1b[", coloured)
        self.assertEqual(strip(coloured), boxed)  # color adds nothing but color

    def test_severities_have_their_own_colors_and_mentions_are_dim(self):
        (self.root / "b.py").write_text('SUPPORTED = ["gpt-4o", "claude-3-opus"]\nm = {"model": "gpt-4-0314"}\n', encoding="utf-8")
        result = scan(self.root)
        coloured = terminal.render(result, color=True)
        self.assertIn("\x1b[31;1mHIGH", coloured)
        self.assertIn("\x1b[33mMEDIUM", coloured)
        self.assertTrue(any(c.use == "mention" for c in result.components))
        self.assertIn("\x1b[2m", coloured)
        self.assertIn("referenced", coloured)

    def test_a_narrow_window_hides_columns_and_says_so(self):
        wide = terminal.render(self.result, width=140)
        narrow = terminal.render(self.result, width=70)
        self.assertNotIn("not shown; widen it", wide)
        self.assertIn("narrow window:", narrow)
        self.assertIn("| Model", narrow)
        self.assertNotIn("| Listed", narrow)

    def test_when_a_table_cannot_fit_the_list_layout_is_used(self):
        shown = terminal.render(self.result, width=30)
        self.assertIn("RISKS", shown)
        self.assertNotIn("| Severity", shown)
        self.assertIn("Fix:", shown)

    def test_verbose_lists_every_place_and_adds_a_key(self):
        shown = terminal.render(self.result, verbose=True)
        self.assertIn("KEY", shown)
        self.assertIn("Confidence  high = used", shown)
        self.assertNotIn("Use -v for every location", shown)

    def test_scanned_text_cannot_drive_the_terminal(self):
        (self.root / "c.py").write_text('m = {"model": "gpt-4o\\x1b[31m-evil"}\n', encoding="utf-8")
        self.assertNotIn("\x1b", terminal.render(scan(self.root)))


class CommandLineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "a.py").write_text(SOURCE, encoding="utf-8")

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["scan", str(self.root), *args])
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def test_plain_is_the_simple_list_and_only_for_the_table_format(self):
        code, out, _ = self.run_cli("--plain")
        self.assertEqual(code, 0)
        self.assertIn("LISTED:", out)
        self.assertNotIn("| Model", out)
        code, _, err = self.run_cli("--plain", "--format", "cyclonedx")
        self.assertEqual(code, 2)
        self.assertIn("--plain only applies to --format table", err)

    def test_a_written_file_is_plain_ascii_tables_without_color(self):
        target = self.root / "out.txt"
        code, out, _ = self.run_cli("-o", str(target))
        text = target.read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertIn("| Model", text)
        self.assertTrue(text.isascii() and "\x1b" not in text)
        self.assertIn("(3 models)", out)

    def test_an_output_file_that_cannot_be_written_is_explained(self):
        code, _, err = self.run_cli("-o", str(self.root / "missing-folder" / "out.txt"))
        self.assertEqual(code, 2)
        self.assertIn("aimanifest: cannot write", err)
        self.assertNotIn("Errno", err)

    def test_a_saved_file_keeps_full_paths_and_whole_model_names(self):
        deep = self.root / "examples" / "open_deep_research" / "scripts"
        deep.mkdir(parents=True)
        (deep / "visual_question_answering_helper.py").write_text(
            'm = {"model": "anthropic.claude-3-sonnet-20240229-v1:0"}\n', encoding="utf-8")
        target = self.root / "out.txt"
        self.run_cli("-o", str(target))
        text = target.read_text(encoding="utf-8")
        self.assertIn("examples/open_deep_research/scripts/visual_question_answering_helper.py:1", text)
        self.assertIn("anthropic.claude-3-sonnet-20240229-v1:0", text)

    def test_help_explains_the_columns_and_the_default_path(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main(["scan", "--help"])
        for text in ("Confidence", "official = named in the provider's own SDK", "default: the current folder"):
            self.assertIn(text, " ".join(out.getvalue().split()))


if __name__ == "__main__":
    unittest.main()
