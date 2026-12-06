import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.core import known
from aimanifest.core.scanner import scan
from aimanifest.output import cyclonedx, terminal

LIST = {"checked": "2030-01-01",
        "official": {"voyager-large": "voyage", "gpt-4o": "openai"},
        "community": {"deep-thing": "deepseek", "@cf/meta/thing": "cloudflare", "vendor/embed-x": "unknown",
                      "side-note": "unknown"}}


class KnownListTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        original = known.data
        self.addCleanup(setattr, known, "data", original)
        known.data = lambda: LIST

    def scan(self, source, name="a.py"):
        (self.root / name).write_text(source, encoding="utf-8")
        return scan(self.root)

    def found(self, result):
        return {c.id: (c.provider, c.listed) for c in result.components}

    def test_listed_names_in_model_settings_and_collections(self):
        result = self.scan('''
LLM_MODEL = "@cf/meta/thing"
def get_available_embedding_models():
    return {"voyager-large": {"dim": 1}, "not-listed": {}}
SUPPORTED_MODELS = ["deep-thing"]
a = os.getenv("EMBEDDING_MODEL", "deep-thing")
b = get_env_value("LLM_MODEL", "gpt-4o")
''')
        self.assertEqual(self.found(result), {
            "@cf/meta/thing": ("cloudflare", "community"), "voyager-large": ("voyage", "official"),
            "deep-thing": ("deepseek", "community"), "gpt-4o": ("openai", "official")})

    def test_list_alone_does_not_make_a_model(self):
        result = self.scan('''
note = "side-note"
log("side-note")
colors = ["side-note"]
x = os.getenv("LOG_LEVEL", "side-note")
y = settings.get("name", "side-note")
''')
        self.assertEqual(self.found(result), {})

    def test_yaml_and_output(self):
        result = self.scan("embedding_model: deep-thing\nmodel: org/mine\n", "c.yaml")
        self.assertEqual(self.found(result), {"deep-thing": ("deepseek", "community"),
                                              "org/mine": ("hf-style", None)})
        shown = terminal.render(result)
        self.assertIn("LISTED", shown)
        self.assertIn("community", shown)
        values = [p["value"] for c in json.loads(cyclonedx.render(result))["components"]
                  for p in c["properties"] if p["name"] == "aimanifest:listed"]
        self.assertEqual(values, ["community", "no"])


class ShippedModelListTest(unittest.TestCase):
    def test_list_is_well_formed(self):
        data = known.data()
        self.assertGreater(len(data["official"]), 100)
        self.assertGreater(len(data["community"]), 3000)
        self.assertEqual(known.level("text-embedding-3-small"), "official")
        for word in ("auto", "default", "text", "base", "fast", "chat"):
            self.assertIsNone(known.level(word), word)
        self.assertFalse(set(data["official"]) & set(data["community"]))


if __name__ == "__main__":
    unittest.main()
