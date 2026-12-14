import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan
from aimanifest.detectors.names import classify
from aimanifest.output import cyclonedx, terminal


def write(root, name, text):
    path = Path(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class NamesTest(unittest.TestCase):
    def test_hosted_names(self):
        for value, provider in [
            ("gpt-4o", "openai"), ("gpt-3.5-turbo", "openai"), ("o3-mini", "openai"),
            ("text-embedding-3-large", "openai"), ("claude-sonnet-4-20250514", "anthropic"),
            ("gemini-2.5-flash", "google"), ("amazon.titan-embed-text-v2:0", "aws-bedrock"),
            ("llama3-70b-8192", "groq"), ("mistral-large-latest", "mistral"), ("llama3.2:3b", "ollama"),
        ]:
            self.assertEqual(classify(value), (provider, value), value)

    def test_prefixes(self):
        self.assertEqual(classify("openai/gpt-4o"), ("openai", "gpt-4o"))
        self.assertEqual(classify("openai/gpt-oss-120b"), ("hf-style", "openai/gpt-oss-120b"))
        self.assertEqual(classify("ollama_chat/qwen2.5:7b"), ("ollama", "qwen2.5:7b"))
        self.assertEqual(classify("models/gemini-2.5-pro"), ("google", "gemini-2.5-pro"))
        self.assertEqual(classify("meta/llama-3.1-8b-instruct")[0], "api-catalog")

    def test_not_models(self):
        for value in ["claude-code", "command-line", "gpt-", "str", "mistral_ai", "amazon.com",
                      "application/json", "auto", "gemini"]:
            self.assertIsNone(classify(value), value)


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def models(self):
        return [(c.provider, c.id) for c in scan(self.root).components]

    def test_hosted_names_without_a_model_context_are_only_mentions(self):
        write(self.root, "a.py", '''
client.chat.completions.create(model="gpt-4o")
Embedding(deployment_name="text-embedding-3-large")
Other(deployment_name="my-private-deployment")
if name.startswith("gpt-4"):
    label = "claude-3-opus"
''')
        write(self.root, "c.yml", "model: claude-3-5-sonnet\n")
        # a name that clearly is a hosted model is listed wherever it appears; a private deployment name is not
        self.assertEqual(self.models(), [("anthropic", "claude-3-5-sonnet"), ("anthropic", "claude-3-opus"),
                                         ("openai", "gpt-4"), ("openai", "gpt-4o"),
                                         ("openai", "text-embedding-3-large")])
        mentions = {c.id for c in scan(self.root).components
                    if all(e.rule.endswith(".reference") for e in c.evidence)}
        self.assertEqual(mentions, {"claude-3-opus", "gpt-4"})

    def test_fallback_lists(self):
        write(self.root, "a.py", """
LiteLlm(model='gemini/gemini-2.5-pro', fallbacks=['anthropic/claude-sonnet-4-5-20250929', 'openai/gpt-4o'])
Other(fallbacks=['retry/later', 'default'])
""")
        self.assertEqual(self.models(), [("anthropic", "claude-sonnet-4-5-20250929"),
                                         ("google", "gemini-2.5-pro"), ("openai", "gpt-4o")])

    def test_short_name_merges_only_for_sentence_transformers(self):
        write(self.root, "a.py", '''
SentenceTransformer("all-MiniLM-L6-v2")
SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
AutoModel.from_pretrained("gpt2")
AutoModel.from_pretrained("someone/gpt2")
''')
        result = scan(self.root)
        self.assertEqual([c.id for c in result.components],
                         ["gpt2", "sentence-transformers/all-MiniLM-L6-v2", "someone/gpt2"])
        self.assertEqual(len(result.components[1].evidence), 2)

    def test_constants_from_other_files(self):
        write(self.root, "pkg/__init__.py", "")
        write(self.root, "pkg/settings.py", 'CHOSEN = "org/imported"\nCHAT = "gpt-4o-mini"\n')
        write(self.root, "pkg/use.py", '''
from .settings import CHOSEN
from pkg import settings
AutoModel.from_pretrained(CHOSEN)
client.create(model=settings.CHAT)
''')
        result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt-4o-mini", "org/imported"])
        self.assertEqual(result.components[1].evidence[0].defined, "pkg/settings.py:1")
        self.assertIn("[name set at pkg/settings.py:1]", terminal.render(result))
        self.assertEqual(result.unresolved, [])

    def test_ambiguous_import_is_not_guessed(self):
        write(self.root, "a/settings.py", 'CHOSEN = "org/first"\n')
        write(self.root, "b/settings.py", 'CHOSEN = "org/second"\n')
        write(self.root, "use.py", "from settings import CHOSEN\nAutoModel.from_pretrained(CHOSEN)\n")
        result = scan(self.root)
        self.assertEqual(result.components, [])
        self.assertEqual(len(result.unresolved), 1)

    def test_shell(self):
        write(self.root, "get_models.sh", '''
# wget https://x.test/commented.pt
wget https://x.test/a/net_7b_stage2.zip -P checkpoints
curl -O https://x.test/vision.safetensors
case "$s" in
    "7b") model="net-fast_7b_llm.int4" ;;
esac
huggingface-cli download org/from-cli --local-dir d
huggingface-cli download org/data --repo-type dataset
python run.py --model-path org/from-option --output_dir out/run1
model_dir="$base/x"
''')
        write(self.root, "setup.sh", "wget https://x.test/source-code.zip\n")
        self.assertEqual([i for _, i in self.models()],
                         ["net-fast_7b_llm.int4", "net_7b_stage2", "org/from-cli", "org/from-option",
                          "vision.safetensors"])

    def test_weight_files_are_listed_not_read(self):
        write(self.root, "w/model.safetensors", "not really weights")
        write(self.root, "w/pytorch_model-00001.bin", "x")
        write(self.root, "w/firmware.bin", "x")
        result = scan(self.root)
        self.assertEqual([w.file for w in result.weight_files],
                         ["w/model.safetensors", "w/pytorch_model-00001.bin"])
        bom = json.loads(cyclonedx.render(result))
        self.assertEqual({c["type"] for c in bom["components"]}, {"file"})


if __name__ == "__main__":
    unittest.main()
