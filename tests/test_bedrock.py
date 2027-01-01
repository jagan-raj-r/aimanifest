"""Amazon Bedrock end-of-life dates: the page parser, and the check that uses them."""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import update_retirements  # noqa: E402

PAGE = """<table>
<tr><th>Model provider</th><th>Model name</th><th>Model ID</th><th>Regions</th><th>Legacy date</th><th>EOL date</th><th>Public</th></tr>
<tr><td>Anthropic</td><td>Claude 3 Haiku</td><td>anthropic.claude-3-haiku-20240307-v1:0</td><td>ap-south-1</td><td>October 10, 2026</td><td>November 13, 2026</td><td>October 10, 2026</td></tr>
<tr><td>sa-east-1</td><td>October 13, 2026</td><td>November 2, 2026</td><td>October 13, 2026</td></tr>
<tr><td>AI21 Labs</td><td>Jamba</td><td>not an id</td><td>us-east-1</td><td>May 26, 2026</td><td>November 26, 2026</td><td>August 26, 2026</td></tr>
</table>"""


class BedrockTest(unittest.TestCase):
    def test_the_parser_keeps_the_earliest_date_of_a_model_and_skips_rows_without_an_id(self):
        self.assertEqual(update_retirements.bedrock(PAGE),
                         {"anthropic.claude-3-haiku-20240307-v1:0": {"shutdown": "2026-11-02"}})

    def test_a_retired_bedrock_model_is_reported_even_with_a_region_prefix(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.py").write_text(
                'llm = Chat(model_id="us.anthropic.claude-3-haiku-20240307-v1:0")\n', encoding="utf-8")
            result = scan(Path(folder), today=datetime.date(2027, 1, 2))
        rules = {(f.rule, f.severity) for f in result.findings}
        self.assertIn(("retired-model", "high"), rules)
        self.assertIn("earliest Region", next(f.note for f in result.findings if f.rule == "retired-model"))
        self.assertIn("Amazon Bedrock", result.list_note)


if __name__ == "__main__":
    unittest.main()
