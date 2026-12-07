"""Checks the output against the official CycloneDX 1.6 schema.

Needs the validator: pip install -e ".[dev]". Without it the schema tests are skipped.
"""
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan
from aimanifest.enrich import huggingface
from aimanifest.output import cyclonedx

try:
    from cyclonedx.schema import SchemaVersion
    from cyclonedx.validation.json import JsonStrictValidator
    VALIDATOR = JsonStrictValidator(SchemaVersion.V1_6)
except ImportError:
    VALIDATOR = None

SHA = "0123456789abcdef0123456789abcdef01234567"
SOURCE = '''
a = AutoModel.from_pretrained("org/loose", trust_remote_code=True)
b = AutoModel.from_pretrained("org/custom", revision="main")
c = SentenceTransformer("all-MiniLM-L6-v2")
d = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
e = AutoModel.from_pretrained("org/missing")
model = "gpt-3.5-turbo"
def load(path):
    AutoModel.from_pretrained(path, trust_remote_code=True)
'''
CARDS = {"org/loose": {"license": "apache-2.0", "base_model": "org/base"},
         "org/custom": {"license": "other", "license_name": "some-terms",
                         "license_link": "https://example.com/terms?v=1"},
         "sentence-transformers/all-MiniLM-L6-v2": {}}


def ask(name):
    if name not in CARDS:
        return {"status": "not-found"}
    return huggingface.parse({"id": name, "sha": SHA, "gated": "auto", "cardData": CARDS[name]})


def build(online=True):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "project"
        root.mkdir()
        (root / "a.py").write_text(SOURCE, encoding="utf-8")
        (root / "model.pt").write_text("x", encoding="utf-8")
        (root / "b.ipynb").write_text(json.dumps({"cells": [
            {"cell_type": "code", "source": 'model = "claude-3-opus-latest"'}]}), encoding="utf-8")
        result = scan(root)
        if online:
            huggingface.enrich(result, ask=ask, path=Path(folder) / "cache.json")
        return result, cyclonedx.render(result)


def risks(entry):
    return sorted(json.loads(p["value"])["rule"] for p in entry.get("properties", []) if p["name"] == "aimanifest:risk")


class ContentTest(unittest.TestCase):
    def test_risks_sit_on_the_component_they_affect(self):
        result, text = build()
        document = json.loads(text)
        by_name = {c["name"]: c for c in document["components"]}
        self.assertEqual(risks(by_name["loose"]), ["remote-code", "unpinned-model"])
        self.assertIn("unpinned-model", risks(by_name["all-MiniLM-L6-v2"]))  # also from the short name
        self.assertIn("retired-model", risks(by_name["gpt-3.5-turbo"]))
        self.assertEqual(risks(by_name["model.pt"]), ["pickle-weights"])
        self.assertEqual(risks(document), ["remote-code"])  # the model is chosen at run time
        placed = sum(len(risks(c)) for c in document["components"]) + len(risks(document))
        self.assertEqual(placed, len(result.findings))

    def test_licenses(self):
        by_name = {c["name"]: c for c in json.loads(build()[1])["components"]}
        self.assertEqual(by_name["loose"]["licenses"], [{"license": {"id": "Apache-2.0"}}])
        self.assertEqual(by_name["custom"]["licenses"],
                         [{"license": {"name": "some-terms", "url": "https://example.com/terms?v=1"}}])
        self.assertNotIn("licenses", by_name["all-MiniLM-L6-v2"])


@unittest.skipIf(VALIDATOR is None, "CycloneDX validator not installed")
class SchemaTest(unittest.TestCase):
    def assertValid(self, text):
        self.assertIsNone(VALIDATOR.validate_str(text))

    def test_offline_and_online_output(self):
        self.assertValid(build(online=False)[1])
        self.assertValid(build()[1])

    def test_empty_project(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertValid(cyclonedx.render(scan(Path(folder))))

    def test_every_license_id_is_known_to_the_schema(self):
        document = json.loads(build()[1])
        document["components"][0]["licenses"] = [{"license": {"id": i}} for i in cyclonedx.SPDX.values()]
        for license_id in cyclonedx.SPDX.values():
            document["components"][0]["licenses"] = [{"license": {"id": license_id}}]
            self.assertIsNone(VALIDATOR.validate_str(json.dumps(document)), license_id)

    def test_the_validator_rejects_a_bad_document(self):
        document = json.loads(build(online=False)[1])
        document["components"][0]["type"] = "not-a-type"
        self.assertIsNotNone(VALIDATOR.validate_str(json.dumps(document)))


if __name__ == "__main__":
    unittest.main()
