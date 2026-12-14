"""Confidence and use: how sure the tool is that a name is a model, and whether the code uses it."""
import contextlib
import datetime
import io
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest import cli
from aimanifest.core import confidence
from aimanifest.core.model import Component, Evidence
from aimanifest.core.scanner import scan
from aimanifest.output import cyclonedx

CODE = '''
client.create(model="gpt-4o")
PRICES = {"claude-3-opus": 15.0, "claude-3-sonnet": 3.0}
thing = AutoModel.from_pretrained("someorg/some-model")
LISTING = ["someorg/other-model-a", "someorg/other-model-b"]
setting = dict(model="my-net_7b_stage3")
'''


def component(provider, rules, listed=None):
    return Component("x", provider, [Evidence("a.py", 1, rule) for rule in rules], listed=listed)


class AssessTest(unittest.TestCase):
    def test_levels(self):
        cases = [
            (component("openai", ["python.keyword"]), ("high", "used")),
            (component("hf-style", ["hf.from_pretrained"]), ("high", "used")),
            (component("unknown", ["python.keyword"]), ("medium", "used")),
            (component("download", ["shell.download"]), ("medium", "used")),
            (component("openai", ["python.string.reference"]), ("medium", "mention")),
            (component("hf-style", ["python.listed-collection.reference"], listed="community"), ("medium", "mention")),
            (component("hf-style", ["python.listed-collection.reference"]), ("low", "mention")),
            (component("hf-style", ["python.listed-collection.reference", "hf.from_pretrained"]), ("high", "used")),
        ]
        for item, expected in cases:
            self.assertEqual(confidence.assess(item), expected, (item.provider, [e.rule for e in item.evidence]))


class ScanTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "a.py").write_text(CODE, encoding="utf-8")

    def labels(self, result):
        return {c.id: (c.confidence, c.use) for c in result.components}

    def test_a_scan_labels_every_model(self):
        labels = self.labels(scan(self.root, today=datetime.date(2026, 12, 7)))
        self.assertEqual(labels["gpt-4o"], ("high", "used"))
        self.assertEqual(labels["someorg/some-model"], ("high", "used"))
        self.assertEqual(labels["claude-3-opus"], ("medium", "mention"))

    def test_the_filter_hides_lower_models_and_says_so(self):
        result = scan(self.root)
        kept = confidence.at_least(result, "high")
        self.assertTrue(all(c.confidence == "high" for c in kept.components))
        self.assertEqual(kept.hidden, len(result.components) - len(kept.components))
        self.assertGreater(kept.hidden, 0)
        self.assertEqual(confidence.at_least(result, "low").hidden, 0)

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["scan", str(self.root), *args])
        return code, out.getvalue()

    def test_the_command_line_option(self):
        _, everything = self.run_cli()
        _, strict = self.run_cli("--min-confidence", "high")
        self.assertIn("claude-3-opus", everything)
        self.assertNotIn("claude-3-opus", strict)
        self.assertIn("more below --min-confidence not shown", strict)
        self.assertIn("CONFIDENCE", everything)

    def test_cyclonedx_carries_both_labels(self):
        document = json.loads(cyclonedx.render(scan(self.root)))
        by_name = {c["name"]: {p["name"]: p["value"] for p in c["properties"]}
                   for c in document["components"] if c["type"] == "machine-learning-model"}
        self.assertEqual(by_name["gpt-4o"]["aimanifest:confidence"], "high")
        self.assertEqual(by_name["gpt-4o"]["aimanifest:use"], "used")
        self.assertEqual(by_name["claude-3-opus"]["aimanifest:use"], "mention")


if __name__ == "__main__":
    unittest.main()
