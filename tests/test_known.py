import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.core import known
from aimanifest.core.scanner import scan
from aimanifest.output import cyclonedx, terminal

LIST = {"schema_version": 1, "checked": {"names": "2030-01-01", "retirements": "2030-01-01"},
        "sources": {"names": [], "retirements": {}}, "models": {
            "voyager-large": {"provider": "voyage", "tier": "official"},
            "gpt-4o": {"provider": "openai", "tier": "official"},
            "deep-thing": {"provider": "deepseek", "tier": "community"},
            "@cf/meta/thing": {"provider": "cloudflare", "tier": "community"},
            "vendor/embed-x": {"provider": "unknown", "tier": "community"},
            "side-note": {"provider": "unknown", "tier": "community"},
            "old-thing": {"provider": "openai", "tier": "lifecycle", "status": "deprecated"},
            "llama3.1": {"provider": "ollama", "tier": "community"}}}


class KnownListTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        original = known.data
        self.addCleanup(setattr, known, "data", original)
        known.data = lambda: LIST

    def test_ollama_name_with_a_tag_is_known(self):
        self.assertEqual(known.match("llama3.1:8b"), ("ollama", "llama3.1:8b"))
        self.assertEqual(known.match("llama3.1"), ("ollama", "llama3.1"))
        self.assertIsNone(known.match("deep-thing:8b"))  # only Ollama names take a tag
        self.assertIsNone(known.match("notamodel:8b"))

    def test_a_bare_ollama_word_does_not_count_in_a_list(self):
        self.assertEqual(known.match("llama3.1", collection=True), None)
        self.assertEqual(known.match("llama3.1:8b", collection=True), ("ollama", "llama3.1:8b"))
        self.assertEqual(known.match("deep-thing", collection=True), ("deepseek", "deep-thing"))
        found = self.found(self.scan('PROVIDERS = ["llama3.1", "deep-thing"]\nmodel = "llama3.1"\n'))
        self.assertEqual(found, {"llama3.1": ("ollama", "community")})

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

    def test_a_name_only_on_a_deprecation_page_is_not_a_known_name(self):
        self.assertIsNone(known.level("old-thing"))
        self.assertIsNone(known.match("old-thing"))
        self.assertEqual(known.match("gpt-4o"), ("openai", "gpt-4o"))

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
        self.assertIn("Listed", shown)
        self.assertIn("community", shown)
        values = [p["value"] for c in json.loads(cyclonedx.render(result))["components"]
                  for p in c["properties"] if p["name"] == "aimanifest:listed"]
        self.assertEqual(values, ["community", "no"])


class ContextTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_compose_defaults(self):
        (self.root / "docker-compose.yml").write_text("""
services:
  embed:
    command: >
      --model ${VLLM_EMBED_MODEL:-BAAI/bge-m3}
      --port ${PORT:-8000}
  rerank:
    command:
      - --model
      - ${VLLM_RERANK_MODEL:-BAAI/bge-reranker-v2-m3}
    # ${OTHER_MODEL:-skip/this-one}
""", encoding="utf-8")
        result = scan(self.root)
        self.assertEqual([(c.provider, c.id) for c in result.components],
                         [("hf-style", "BAAI/bge-m3"), ("hf-style", "BAAI/bge-reranker-v2-m3")])

    def test_mentions_do_not_raise_retirement_warnings(self):
        (self.root / "a.py").write_text('''
def prefetch(models=None):
    import tiktoken
    if models is None:
        models = ["gpt-4", "text-embedding-ada-002"]
    return tiktoken
RESPONSES = {200: {"content": {"example": {"configuration": {"llm_model": "gpt-3.5-turbo"}}}}}
client.chat(model="gpt-4")
other = {"llm_model": "o1-mini"}
''', encoding="utf-8")
        result = scan(self.root, today=__import__("datetime").date(2030, 1, 1))
        self.assertEqual(sorted(c.id for c in result.components),
                         ["gpt-3.5-turbo", "gpt-4", "o1-mini", "text-embedding-ada-002"])  # still listed as models
        warned = sorted((f.model, f.evidence.line) for f in result.findings if f.rule == "retired-model")
        self.assertEqual(warned, [("gpt-4", 8), ("o1-mini", 9)])  # only real uses


class ShippedModelListTest(unittest.TestCase):
    def test_list_is_well_formed(self):
        models = known.data()["models"]
        tiers = [record["tier"] for record in models.values()]
        self.assertGreater(tiers.count("official"), 100)
        self.assertGreater(tiers.count("community"), 3000)
        self.assertEqual(known.level("text-embedding-3-small"), "official")
        for word in ("auto", "default", "text", "base", "fast", "chat"):
            self.assertIsNone(known.level(word), word)


if __name__ == "__main__":
    unittest.main()
