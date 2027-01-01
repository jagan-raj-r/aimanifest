import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan
from aimanifest.detectors import config


class EnvTest(unittest.TestCase):
    def test_model_keys_are_read_and_nothing_else(self):
        found = config.scan_env(
            "# LLM_MODEL=gpt-4o\n"
            "LLM_MODEL=gpt-4o-mini\n"
            "export EMBEDDING_MODEL=\"text-embedding-3-small\"  # note\n"
            "OPENAI_API_KEY=gpt-4o-secret\n"
            "TITLE=gpt-4\n"
            "MODEL_NAME=your-model-here\n"
            "LLM_MODEL_PATH=/models/x.gguf\n"
            "TOKENIZER_MODEL=gpt-4\n")
        self.assertEqual([(n, m, r) for n, _, m, r in found],
                         [(2, "gpt-4o-mini", "env.key"), (3, "text-embedding-3-small", "env.key"),
                          (8, "gpt-4", "env.key.reference")])

    def test_a_template_is_not_a_model(self):
        self.assertEqual(config.scan_env("LLM_MODEL=${DEFAULT_MODEL}\nMODEL_NAME=\n"), [])


class JsonAndTomlTest(unittest.TestCase):
    def test_json_keys_in_any_case_and_depth(self):
        found = config.scan_json('{"ModelId": "gpt-4o", "chat": {"deploymentName": "gpt-4o-mini"},\n'
                                 ' "models": ["claude-3-haiku-20240307", "hello"], "title": "gpt-4"}')
        self.assertEqual(sorted(m for _, _, m, _ in found), ["claude-3-haiku-20240307", "gpt-4o", "gpt-4o-mini"])

    def test_json_that_is_not_a_settings_file_only_mentions(self):
        used = config.scan_json('{"model": "gpt-4o"}', settings=True)
        mentioned = config.scan_json('{"model": "gpt-4o"}', settings=False)
        self.assertEqual((used[0][3], mentioned[0][3]), ("json.key", "json.key.reference"))
        self.assertTrue(config.is_settings_name("appsettings.json"))
        self.assertTrue(config.is_settings_name("testsettings.json"))
        self.assertFalse(config.is_settings_name("chat_completions_response.json"))

    def test_a_placeholder_inside_a_path_is_not_a_model(self):
        self.assertEqual(config.scan_json('{"model": "meta-llama/your-model-path"}'), [])

    def test_toml_model_keys_only(self):
        found = config.scan_toml('[llm]\nmodel = "gpt-4o"\n[server]\nname = "gpt-4"\n')
        self.assertEqual([(n, m) for n, _, m, _ in found], [(2, "gpt-4o")])

    def test_broken_files_raise_a_readable_error(self):
        with self.assertRaisesRegex(ValueError, "not valid JSON"):
            config.scan_json("{ not json")
        with self.assertRaisesRegex(ValueError, "not valid TOML"):
            config.scan_toml("a = ")


class DockerfileTest(unittest.TestCase):
    def test_env_arg_and_run_lines(self):
        source = ("FROM python:3.11\nENV LLM_MODEL=mistral:7b-instruct\nARG EMBED_MODEL bge-m3\n"
                  "RUN huggingface-cli download BAAI/bge-m3 \\\n    --local-dir /m\n")
        found = config.scan_dockerfile(source, "Dockerfile")
        self.assertEqual({(n, m) for n, _, m, _ in found},
                         {(2, "mistral:7b-instruct"), (3, "bge-m3"), (4, "BAAI/bge-m3")})


class ScanFilesTest(unittest.TestCase):
    def scan(self, files):
        with tempfile.TemporaryDirectory() as folder:
            for name, content in files.items():
                (Path(folder) / name).write_text(content, encoding="utf-8")
            result = scan(Path(folder))
            return {c.id for c in result.components}, result

    def test_settings_files_are_scanned(self):
        names, result = self.scan({".env.example": "LLM_MODEL=gpt-4o-mini\n", "a.toml": 'model = "gpt-4o"\n',
                                   "s.json": '{"model": "claude-3-haiku-20240307"}',
                                   "Dockerfile": "ENV LLM_MODEL=llama3.1:8b\n"})
        self.assertEqual(names, {"gpt-4o-mini", "gpt-4o", "claude-3-haiku-20240307", "llama3.1:8b"})
        self.assertEqual(result.files_total, 4)

    def test_lock_files_and_broken_files(self):
        names, result = self.scan({"package-lock.json": '{"model": "gpt-4o"}', "bad.json": "{",
                                   "ok.json": '{"x": 1}'})
        self.assertEqual(names, set())
        self.assertEqual(result.skipped, ["bad.json: not valid JSON"])


if __name__ == "__main__":
    unittest.main()


class BaseModelKeyTest(unittest.TestCase):
    def test_model_type_names_a_base_model_as_a_mention(self):
        source = '{"model": {"model_type": "bert-base-uncased", "head": "linear"}}'
        self.assertEqual(config.scan_json(source, settings=True),
                         [(1, "unknown", "bert-base-uncased", "json.key.reference")])

    def test_an_architecture_word_is_not_a_model(self):
        self.assertEqual(config.scan_json('{"model_type": "bert", "base_model": "default-style"}'), [])

    def test_a_file_in_a_configs_folder_counts_as_settings(self):
        self.assertTrue(config.is_settings_path("configs/run_one.json"))
        self.assertTrue(config.is_settings_path("app/Config/run_one.json"))
        self.assertFalse(config.is_settings_path("data/sample_response.json"))
