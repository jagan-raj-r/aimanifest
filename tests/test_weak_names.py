"""Weak names (no provider shape) in a clear model setting: found when they carry a signal, never when they
could be a label. Found on LightRAG and crewAI-examples."""
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan
from aimanifest.detectors import names


def ids(code):
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "a.py").write_text(code, encoding="utf-8")
        return sorted(c.id for c in scan(Path(folder)).components)


class SignalTest(unittest.TestCase):
    def test_names_with_a_signal(self):
        for value in ("mistral-nemo:latest", "FRIDA:latest", "qwen2.5-coder:7b", "bge-m3:latest",
                      "llama3.1", "llama3.2", "glm-4-flashx", "all-MiniLM-L6-v2", "eleven_multilingual_v2"):
            self.assertIsNotNone(names.unfamiliar(value), value)

    def test_names_that_could_be_labels(self):
        for value in ("default", "auto", "studio-default", "arctic-embed", "openhermes", "v2", "1.0", "key:value",
                      "http:x", "settings.model", "a.b"):
            self.assertIsNone(names.unfamiliar(value), value)


class SettingTest(unittest.TestCase):
    def test_a_parameter_default_is_a_model_setting(self):
        self.assertEqual(ids('def build(prompt, model: str = "glm-4-flashx"):\n    pass\n'), ["glm-4-flashx"])

    def test_an_environment_default_with_a_tag(self):
        self.assertEqual(ids('import os\nm = os.getenv("LLM_MODEL", "mistral-nemo:latest")\n'),
                         ["mistral-nemo:latest"])

    def test_a_keyword_in_a_runtime_call(self):
        self.assertEqual(ids('llm = Ollama(model="llama3.1")\n'), ["llama3.1"])

    def test_not_outside_a_clear_setting(self):
        self.assertEqual(ids('label = "mistral-nemo:latest"\ndef f(note: str = "llama3.1"):\n    pass\n'), [])


if __name__ == "__main__":
    unittest.main()
