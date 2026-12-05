import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.cli import main
from aimanifest.core.scanner import scan

PYTHON = '''
from transformers import AutoModel, AutoTokenizer
model = AutoModel.from_pretrained("org-a/loader-model")
tok = AutoTokenizer.from_pretrained("bare-model-base")
other = AutoModel.from_pretrained(args.model)
embed = Embedding(model_name="org-b/keyword-model")
DEFAULT_CHAT_MODEL = "org-c/assigned-model"
parser.add_argument("--model-path", default="org-d/option-model")
class Config:
    model_name_or_path: str = field(default="org-e/field-model")
def valid_models():
    return ["org-f/listed-model"]

# model = "org-x/commented-out"
"""model = "org-x/docstring" """
content_type = "application/json"
model_path = "checkpoints/local-run"
model_name = "PATH/to/Model"
weights_model = "org-x/file.json"
dataset = load_dataset("org-x/a-dataset")
role = "Model_Recommendation_Agent"
model_type = "str"
'''


def write(root, name, text):
    path = Path(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def ids(self, **kwargs):
        return [c.id for c in scan(self.root, **kwargs).components]

    def test_python_contexts_and_no_junk(self):
        write(self.root, "app.py", PYTHON)
        self.assertEqual(self.ids(), [
            "bare-model-base", "org-a/loader-model", "org-b/keyword-model", "org-c/assigned-model",
            "org-d/option-model", "org-e/field-model", "org-f/listed-model"])
        self.assertEqual(len(scan(self.root).unresolved), 1)

    def test_one_entry_with_all_locations(self):
        write(self.root, "a.py", 'model = "Org/Same"\n')
        write(self.root, "b.yaml", "base_model: org/same\n")
        result = scan(self.root)
        self.assertEqual(len(result.components), 1)
        self.assertEqual([e.file for e in result.components[0].evidence], ["a.py", "b.yaml"])

    def test_notebook_code_cells_only(self):
        write(self.root, "n.ipynb", json.dumps({"cells": [
            {"cell_type": "markdown", "source": ['model = "org-x/markdown"']},
            {"cell_type": "code", "source": ["!pip install x\n", 'model_id = "org/in-notebook"']}]}))
        self.assertEqual(self.ids(), ["org/in-notebook"])

    def test_variables_passed_to_loaders_are_followed(self):
        write(self.root, "v.py", '''
model_id = "gpt2-large"
GPT2LMHeadModel.from_pretrained(model_id)

def load():
    name = "org/dolly"
    AutoConfig.from_pretrained(name)
    pipeline("text-generation", model=name)

class Wrapper:
    def __init__(self):
        self.checkpoint = "org/on-self"
    def go(self):
        return AutoModel.from_pretrained(self.checkpoint)
''')
        result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["gpt2-large", "org/dolly", "org/on-self"])
        self.assertEqual([e.line for e in result.components[1].evidence], [7, 8])
        self.assertEqual(result.unresolved, [])

    def test_runtime_values_stay_unresolved(self):
        write(self.root, "r.py", '''
name = "module-level-model"

def by_argument(name):
    AutoModel.from_pretrained(name)

def by_default(path="org/default-model"):
    AutoModel.from_pretrained(path)

def by_environment():
    chosen = os.getenv("M", "org/fallback")
    AutoModel.from_pretrained(chosen)

def by_loop(names):
    for item in names:
        AutoModel.from_pretrained(item)

AutoModel.from_pretrained(args.model)
AutoModel.from_pretrained(os.environ["M"])
''')
        result = scan(self.root)
        # defaults are reported, but the load is still marked as decided at runtime
        self.assertEqual([c.id for c in result.components], ["org/default-model", "org/fallback"])
        self.assertEqual([e.line for e in result.unresolved], [5, 8, 12, 16, 18, 19])

    def test_datasets_and_mocks_are_not_models(self):
        write(self.root, "d.py", '''
snapshot_download(repo_id="org/a-dataset", repo_type="dataset")
hf_hub_download("org/another", "f", repo_type="dataset")
args = {"repo_id": "org/third", "repo_type": "dataset"}
repo = "org/some-repo"
llm = Llm(model="mock/pretend")
''')
        self.assertEqual(self.ids(), [])

    def test_notebook_magics(self):
        write(self.root, "m.ipynb", json.dumps({"cells": [
            {"cell_type": "code", "source": "if x:\n    !pip install a \\\n      b\nfiles = !ls\nmodel = 'org/after-magic'"},
            {"cell_type": "code", "source": "%%bash\necho (("}]}))
        result = scan(self.root)
        self.assertEqual([c.id for c in result.components], ["org/after-magic"])
        self.assertEqual(result.skipped, [])

    def test_tests_are_skipped_unless_asked(self):
        write(self.root, "tests/test_a.py", 'model = "org/in-test"\n')
        self.assertEqual(self.ids(), [])
        self.assertEqual(self.ids(include_tests=True), ["org/in-test"])

    def test_scanned_code_is_never_run(self):
        marker = self.root / "ran.txt"
        write(self.root, "evil.py", f'open({str(marker)!r}, "w").write("x")\n')
        scan(self.root)
        self.assertFalse(marker.exists())

    def test_broken_file_is_reported(self):
        write(self.root, "bad.py", "def (:\n")
        write(self.root, "bad.ipynb", "not json")
        self.assertEqual(len(scan(self.root).skipped), 2)

    def test_cli(self):
        write(self.root, "app.py", 'model = "org/cli-model"\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["scan", str(self.root), "--format", "cyclonedx"]), 0)
        self.assertEqual(json.loads(out.getvalue())["components"][0]["name"], "cli-model")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["scan", str(self.root / "missing")]), 2)


if __name__ == "__main__":
    unittest.main()
