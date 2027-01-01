"""The light JavaScript and TypeScript reader."""
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan
from aimanifest.detectors.javascript import scan_javascript


class JavaScriptReaderTest(unittest.TestCase):
    def names(self, source):
        return [(line, model_id, rule) for line, _, model_id, rule in scan_javascript(source)]

    def test_model_keys(self):
        self.assertEqual(self.names('const llm = new ChatOpenAI({ modelName: "gpt-4o", temperature: 0 });'),
                         [(1, "gpt-4o", "js.key")])
        self.assertEqual(self.names("const config = { 'model': 'claude-3-5-sonnet-20241022' }"),
                         [(1, "claude-3-5-sonnet-20241022", "js.key")])

    def test_provider_calls(self):
        self.assertEqual(self.names('const m = openai("gpt-4o-2024-08-06");'),
                         [(1, "gpt-4o-2024-08-06", "js.provider-call")])

    def test_environment_default(self):
        self.assertEqual(self.names('const m = process.env.OLLAMA_MODEL || "llama3.1:8b";'),
                         [(1, "llama3.1:8b", "js.env-default")])

    def test_hugging_face_loader(self):
        self.assertEqual(self.names('const p = await pipeline("feature-extraction", "Xenova/all-MiniLM-L6-v2");'),
                         [(1, "Xenova/all-MiniLM-L6-v2", "js.hf-loader")])

    def test_a_clear_hosted_name_anywhere_is_only_a_mention(self):
        self.assertEqual(self.names("const T = { 'claude-3-5-haiku-20241022': 2, note: 'thinking-mode-fast' };"),
                         [(1, "claude-3-5-haiku-20241022", "js.string.reference")])

    def test_comments_templates_placeholders_and_other_keys_are_ignored(self):
        source = '''// model: "gpt-4o-mini"
/* model: "gpt-3.5-turbo" */
const a = { model: `${base}-x`, modelId: "<your model>", name: "gpt-4o" };
const url = "https://example.com/model";
'''
        # only the name under a non-model key is left, and it is a mention
        self.assertEqual(self.names(source), [(3, "gpt-4o", "js.string.reference")])

    def test_a_scanned_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "src").mkdir()
            (Path(folder) / "src" / "chat.ts").write_text('export const settings = { model: "gpt-4o" };\n')
            (Path(folder) / "src" / "chat.test.ts").write_text('export const t = { model: "gpt-3.5-turbo" };\n')
            (Path(folder) / "src" / "api.d.ts").write_text('declare const model: "gpt-4";\n')
            result = scan(Path(folder))
        self.assertEqual([c.id for c in result.components], ["gpt-4o"])
        self.assertEqual(result.files_scanned, 1)
        self.assertEqual(result.unread_languages, {})


if __name__ == "__main__":
    unittest.main()
