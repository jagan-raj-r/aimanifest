import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from aimanifest.cli import main
from aimanifest.core.scanner import scan
from aimanifest.output import terminal

SHA = "0123456789abcdef0123456789abcdef01234567"


def write(root, name, text):
    path = Path(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ChecksTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def findings(self):
        return [(f.rule, f.severity, f.evidence.file, f.evidence.line, f.model)
                for f in scan(self.root).findings]

    def test_unpinned_and_pinned_loads(self):
        write(self.root, "a.py", f'''
SHA = "{SHA}"
a = AutoModel.from_pretrained("org/loose")
b = AutoModel.from_pretrained("org/branch", revision="main")
c = AutoModel.from_pretrained("org/pinned", revision="{SHA}")
d = AutoModel.from_pretrained("org/constant", revision=SHA)
def f(rev, **options):
    AutoModel.from_pretrained("org/unknown", revision=rev)
    AutoModel.from_pretrained("org/spread", **options)
    AutoModel.from_pretrained(rev)
client.chat(model="gpt-9")
''')
        self.assertEqual([(rule, line, model) for rule, _, _, line, model in self.findings()],
                         [("unpinned-model", 3, "org/loose"), ("unpinned-model", 4, "org/branch")])

    def test_nemo_loaders_are_not_asked_for_a_revision(self):
        write(self.root, "a.ipynb", json.dumps({"cells": [
            {"cell_type": "code", "source": "import nemo.collections.asr as nemo_asr"},
            {"cell_type": "code", "source": ['nemo_asr.models.ASRModel.from_pretrained("nvidia/canary-1b")', "; ",
                                             'AutoModel.from_pretrained("org/loose")']}]}))
        self.assertEqual([f[4] for f in self.findings()], ["org/loose"])

    def test_remote_code(self):
        write(self.root, "a.py", f'''
AutoModel.from_pretrained("org/x", trust_remote_code=True, revision="{SHA}")
load(trust_remote_code=True)
load(trust_remote_code=False)
config = {{"trust_remote_code": True}}
def f(flag):
    load(trust_remote_code=flag)
''')
        write(self.root, "b.sh", "# --trust-remote-code\nserve --trust-remote-code\n"
                                 "serve --trust_remote_code=False\n")
        write(self.root, "c.yaml", "trust_remote_code: true\nother:\n  trust_remote_code: false\n")
        write(self.root, "d.ipynb", json.dumps({"cells": [{"cell_type": "code", "source":
            "x = 1\n!serve --trust-remote-code"}]}))
        self.assertEqual([(s, file, line, model) for _, s, file, line, model in self.findings()], [
            ("high", "a.py", 3, None), ("high", "a.py", 5, None), ("high", "b.sh", 2, None),
            ("high", "c.yaml", 1, None), ("high", "d.ipynb", 2, None),
            ("medium", "a.py", 2, "org/x")])

    def test_report_says_when_the_model_is_chosen_at_run_time(self):
        write(self.root, "a.py", """
def load(path):
    AutoModel.from_pretrained(path, trust_remote_code=True)
settings = {"trust_remote_code": True}
""")
        result = scan(self.root)
        self.assertEqual([(f.evidence.line, f.runtime) for f in result.findings], [(3, True), (4, False)])
        shown = terminal.render(result, plain=True)
        self.assertIn("a.py:3  (model chosen at run time)", shown)
        self.assertIn("1 place(s) load a model whose name can be set at run time", shown)
        self.assertIn("(run time)", terminal.render(result))  # the table says it in the Model column

    def test_pickle_weights_and_fail_on(self):
        write(self.root, "model.pt", "x")
        write(self.root, "model.safetensors", "x")
        self.assertEqual(self.findings(), [("pickle-weights", "medium", "model.pt", 0, None)])
        with contextlib.redirect_stdout(io.StringIO()) as shown:
            self.assertEqual(main(["scan", str(self.root)]), 0)
            self.assertEqual(main(["scan", str(self.root), "--fail-on", "high"]), 0)
            self.assertEqual(main(["scan", str(self.root), "--fail-on", "medium"]), 1)
        self.assertIn("pickle-weights", shown.getvalue())
        self.assertIn("RISKS", shown.getvalue())


if __name__ == "__main__":
    unittest.main()
