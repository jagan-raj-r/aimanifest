import datetime
import io
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.core import notebook
from aimanifest.core.scanner import scan
from aimanifest.output import terminal


def write(root, name, text):
    path = Path(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class NotebookReaderTest(unittest.TestCase):
    def check(self, document, indent=None):
        text = notebook.strip_outputs(io.StringIO(json.dumps(document, indent=indent)))
        return json.loads(text)

    def test_outputs_are_dropped_and_code_kept(self):
        tricky = 'print("outputs": [1], "{[\\")'
        document = {"cells": [{"cell_type": "code", "source": [tricky, "outputs"],
                               "outputs": [{"data": {"x": 'a]}"\\' * 50}}]},
                              {"cell_type": "markdown", "attachments": {"a.png": {"b": "}"}}, "source": "t"}],
                    "metadata": {"outputs": None}}
        for indent in (None, 1):
            result = self.check(document, indent)
            self.assertEqual(result["cells"][0]["source"], [tricky, "outputs"])
            self.assertEqual(result["cells"][0]["outputs"], [])
            self.assertEqual(result["cells"][1]["attachments"], {})

    def test_values_split_across_chunks(self):
        original, notebook.CHUNK = notebook.CHUNK, 3
        self.addCleanup(setattr, notebook, "CHUNK", original)
        document = {"cells": [{"cell_type": "code", "outputs": ["a\\\"b" * 9], "source": "x = '\\n'"}]}
        self.assertEqual(self.check(document)["cells"][0]["source"], "x = '\\n'")

    def test_large_output_does_not_hide_the_code(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "big.ipynb", json.dumps({"cells": [{
                "cell_type": "code", "source": 'MODEL_ID = "gemini-2.5-flash"',
                "outputs": [{"data": "A" * (8 * 1024 * 1024)}]}]}))
            result = scan(Path(root))
            self.assertEqual([c.id for c in result.components], ["gemini-2.5-flash"])
            self.assertEqual(result.skipped, [])

    def test_unreadable_files_are_named(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "broken.ipynb", '{"cells": [')
            self.assertIn("broken.ipynb", terminal.render(scan(Path(root))))


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def models(self):
        return [(c.provider, c.id) for c in scan(self.root).components]

    def test_unfamiliar_names_need_a_clear_setting(self):
        write(self.root, "a.py", '''
MODEL_ID = "models/genie-4"
client.generate(model="lyria-3.5")
role = "genie-9"
model = "linear"
model_name = "my-model-2"
llm_model = "studio-default"
model_id = "autogen-studio-default"
tokenizer = "fast-bpe-2"
settings = {"model": "thing-7"}
''')
        # lyria-3.5 is on Google's own model list, which names the provider
        self.assertEqual(self.models(), [("google", "genie-4"), ("google", "lyria-3.5"), ("unknown", "thing-7")])

    def test_comments_are_not_scanned(self):
        write(self.root, "a.py", 'MODEL_ID = "gpt-4o"  # @param ["gpt-4.1", "gpt-5"]\n')
        self.assertEqual(self.models(), [("openai", "gpt-4o")])

    def test_lists_urls_and_shell_defaults(self):
        write(self.root, "a.py", '''
models_to_eval = ["gemini-3-pro-preview", "not a model"]
URL = "https://generativelanguage.googleapis.com/v1beta/models/imagen-9.0-x:predict"
''')
        write(self.root, "b.sh", 'echo "MODEL: ${MODEL:=gemini-2.5-flash-latest}"\necho "--model gpt-4o"\n')
        write(self.root, "c.ipynb", json.dumps({"cells": [{"cell_type": "code", "source":
            "%%bash\ncurl https://generativelanguage.googleapis.com/v1/models/veo-9.0:run"}]}))
        self.assertEqual([i for _, i in self.models()],
                         ["gemini-2.5-flash-latest", "gemini-3-pro-preview", "imagen-9.0-x", "veo-9.0"])

    def test_prompt_default_checkpoint_and_nested_route(self):
        write(self.root, "a.py", '''
model_id = Prompt.ask("Model ID", default="Qwen/Qwen2.5-Coder-32B-Instruct")
default_checkpoint = "openai/whisper-large-v3-turbo"
model = LiteLLMModel(model_id="groq/openai/gpt-oss-120b")
kind = Prompt.ask("Kind", default="org/not-a-model")
checkpoint = "runs/step_500"
''')
        self.assertEqual(self.models(), [("groq", "openai/gpt-oss-120b"),
                                         ("hf-style", "openai/whisper-large-v3-turbo"),
                                         ("hf-style", "Qwen/Qwen2.5-Coder-32B-Instruct")])

    def test_router_alias_is_not_a_model_and_mistral_route(self):
        write(self.root, "a.py", '''
models = [{"model_name": "model-group-1", "litellm_params": {"model": "gpt-4o-mini"}},
          {"model_name": "gpt-4o", "litellm_params": {"model": "mistral/mistral-small-latest"}}]
''')
        write(self.root, "b.py", 'router = LiteLLMRouterModel(model_id="model-group-1", model_list=models)\n')
        self.assertEqual(self.models(), [("openai", "gpt-4o"), ("openai", "gpt-4o-mini"),
                                         ("mistral", "mistral-small-latest")])

    def test_openrouter_and_together_routes(self):
        write(self.root, "a.py", 'model = "openrouter/meta-llama/llama-3.1-70b-instruct:free"\n')
        write(self.root, "b.yaml", "model: together_ai/meta-llama/Llama-3.3-70B-Instruct-Turbo\n")
        self.assertEqual(self.models(), [("openrouter", "meta-llama/llama-3.1-70b-instruct:free"),
                                         ("together", "meta-llama/Llama-3.3-70B-Instruct-Turbo")])


class MoreShapesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def scan(self, source):
        write(self.root, "a.py", source)
        return scan(self.root, today=datetime.date(2030, 1, 1))

    def test_capitals_underscores_gguf_paths_and_tables(self):
        result = self.scan('''
self.config.model = self.config.model or "multi-qa-MiniLM-L6-cos-v1"
params = {"model": "all-MiniLM-L6-v2", "dims": 3}
tts = speak(text, model_id="eleven_multilingual_v2")
self.config.model = self.config.model or "nomic-ai/nomic-embed-text-v1.5-GGUF/nomic-embed-text-v1.5.f16.gguf"
KNOWN_DIMS = {"text-embedding-3-small": 1536, "text-embedding-ada-002": 1536, "other": 2}
role = "Not-A-Model-1"
unrelated = {"text-embedding-3-large": 1}
''')
        self.assertEqual(sorted(c.id for c in result.components), sorted([
            "multi-qa-MiniLM-L6-cos-v1", "all-MiniLM-L6-v2", "eleven_multilingual_v2",
            "nomic-ai/nomic-embed-text-v1.5-GGUF/nomic-embed-text-v1.5.f16.gguf",
            "text-embedding-3-large",  # a clear hosted name is listed even in an unrelated dictionary
            "text-embedding-3-small", "text-embedding-ada-002"]))

    def test_a_set_used_to_classify_models_gets_no_retirement_warning(self):
        result = self.scan('''
def is_reasoning(model):
    reasoning_models = {"o1", "o3-mini", "gpt-5"}
    return model in reasoning_models

def call():
    client.chat(model="o1")
''')
        self.assertEqual(sorted(c.id for c in result.components), ["gpt-5", "o1", "o3-mini"])
        self.assertEqual([(f.model, f.evidence.line) for f in result.findings if f.rule == "retired-model"],
                         [("o1", 7)])


if __name__ == "__main__":
    unittest.main()
