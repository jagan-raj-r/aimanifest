"""The JSON, SARIF and Markdown outputs, and the new parts of the CycloneDX output."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest import cli
from aimanifest.core.scanner import scan
from aimanifest.output import cyclonedx, jsonout, markdown, sarif

CODE = '''import torch
m = AutoModel.from_pretrained("org/x", trust_remote_code=True)
w = torch.load("a.pt")
llm = Chat(model="gpt-4")
'''


def scanned():
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "a.py").write_text(CODE, encoding="utf-8")
        return scan(Path(folder)), Path(folder)


class FormatsTest(unittest.TestCase):
    def test_json(self):
        result, _ = scanned()
        document = json.loads(jsonout.render(result))
        self.assertEqual(document["summary"]["models"], 2)
        rules = {r["rule"] for r in document["risks"]}
        self.assertLessEqual({"remote-code", "unpinned-model", "unsafe-load"}, rules)
        unsafe = next(r for r in document["risks"] if r["rule"] == "unsafe-load")
        self.assertEqual((unsafe["file"], unsafe["line"], unsafe["severity"]), ("a.py", 3, "medium"))
        self.assertNotIn("model", unsafe)  # a key with no value is left out

    def test_sarif(self):
        result, _ = scanned()
        document = json.loads(sarif.render(result))
        self.assertEqual(document["version"], "2.1.0")
        run = document["runs"][0]
        ids = [r["id"] for r in run["tool"]["driver"]["rules"]]
        self.assertIn("unsafe-load", ids)
        for entry in run["results"]:
            self.assertEqual(ids[entry["ruleIndex"]], entry["ruleId"])
            self.assertIn(entry["level"], ("error", "warning"))
            location = entry["locations"][0]["physicalLocation"]
            self.assertEqual(location["artifactLocation"]["uri"], "a.py")
            self.assertGreaterEqual(location["region"]["startLine"], 1)
        levels = {e["ruleId"]: e["level"] for e in run["results"]}
        self.assertEqual(levels["remote-code"], "error")
        self.assertEqual(levels["unsafe-load"], "warning")

    def test_markdown(self):
        result, _ = scanned()
        text = markdown.render(result, "Report")
        for wanted in ("# Report", "## Models", "## Risks", "| MEDIUM | unsafe-load", "## What was not read",
                       "EU AI Act", "not a compliance determination"):
            self.assertIn(wanted, text)

    def test_cyclonedx_has_a_subject_dependencies_and_vulnerabilities(self):
        result, root = scanned()
        document = json.loads(cyclonedx.render(result, root))
        self.assertEqual(document["metadata"]["component"]["type"], "application")
        self.assertEqual(document["dependencies"][0]["ref"], "project")
        self.assertEqual(len(document["dependencies"][0]["dependsOn"]), 2)
        vulnerabilities = document["vulnerabilities"]
        self.assertEqual(len(vulnerabilities), len(result.findings))
        refs = {c["bom-ref"] for c in document["components"]} | {"project"}
        for v in vulnerabilities:
            self.assertEqual(v["source"]["name"], "aimanifest")
            self.assertIn(v["affects"][0]["ref"], refs)
            self.assertIn(v["ratings"][0]["severity"], ("high", "medium"))
        # the same risks are still written as properties
        self.assertTrue(any(p["name"] == "aimanifest:risk" for c in document["components"]
                            for p in c.get("properties", [])) or "properties" in document)

    def test_purl_for_a_hugging_face_model(self):
        result, root = scanned()
        document = json.loads(cyclonedx.render(result, root))
        purls = {c["name"]: c.get("purl") for c in document["components"] if c["type"] == "machine-learning-model"}
        self.assertEqual(purls["x"], "pkg:huggingface/org/x")

    def test_the_command_line_writes_each_format(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.py").write_text(CODE, encoding="utf-8")
            for name, check in (("json", json.loads), ("sarif", json.loads)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(cli.main(["scan", folder, "--format", name]), 0)
                check(out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cli.main(["scan", folder, "--format", "markdown"])
            self.assertIn("## Models", out.getvalue())


if __name__ == "__main__":
    unittest.main()
