"""Unsafe loading of pickled weights and downloads of weights that nothing checks."""
import tempfile
import unittest
from pathlib import Path

from aimanifest.core.scanner import scan


def findings(**files):
    with tempfile.TemporaryDirectory() as folder:
        for name, text in files.items():
            (Path(folder) / name.replace("__", ".")).write_text(text, encoding="utf-8")
        result = scan(Path(folder))
    return [(f.rule, f.severity, f.evidence.line) for f in result.findings]


class UnsafeLoadTest(unittest.TestCase):
    def test_torch_load_without_weights_only(self):
        self.assertEqual(findings(a__py="import torch\nm = torch.load('x.pt')\n"),
                         [("unsafe-load", "medium", 2)])

    def test_weights_only_false_is_high(self):
        self.assertEqual(findings(a__py="import torch\nm = torch.load('x.pt', weights_only=False)\n"),
                         [("unsafe-load", "high", 2)])

    def test_weights_only_true_is_fine(self):
        self.assertEqual(findings(a__py="import torch\nm = torch.load('x.pt', weights_only=True)\n"), [])

    def test_aliases_and_from_import(self):
        self.assertEqual(len(findings(a__py="import torch as th\nth.load('x')\n")), 1)
        self.assertEqual(len(findings(a__py="from torch import load\nload('x')\n")), 1)

    def test_other_load_calls_are_left_alone(self):
        self.assertEqual(findings(a__py="import json\njson.load(f)\nyaml.load(f)\n"), [])

    def test_kwargs_may_carry_the_safe_setting(self):
        self.assertEqual(findings(a__py="import torch\ntorch.load('x', **opts)\n"), [])

    def test_numpy_allow_pickle(self):
        self.assertEqual(findings(a__py="import numpy as np\nnp.load('x', allow_pickle=True)\nnp.load('y')\n"),
                         [("unsafe-load", "medium", 2)])

    def test_in_a_notebook(self):
        nb = '{"cells":[{"cell_type":"code","source":["import torch\\n","torch.load(\'a\')"]}]}'
        self.assertEqual(findings(n__ipynb=nb), [("unsafe-load", "medium", 2)])


class UnverifiedDownloadTest(unittest.TestCase):
    URL = "https://example.com/models/net.pth"

    def test_shell_download_of_weights(self):
        self.assertEqual(findings(get__sh=f"wget {self.URL}\n"), [("unverified-download", "medium", 1)])

    def test_a_checked_hash_in_the_script_clears_it(self):
        self.assertEqual(findings(get__sh=f"wget {self.URL}\nsha256sum -c net.sha256\n"), [])

    def test_a_download_that_is_not_a_model_is_left_alone(self):
        self.assertEqual(findings(get__sh="wget https://example.com/data.csv\n"), [])

    def test_python_downloads(self):
        code = f"import torch\nfrom torch.hub import load_state_dict_from_url\nload_state_dict_from_url('{self.URL}')\n"
        self.assertEqual(findings(a__py=code), [("unverified-download", "medium", 3)])
        ok = "from torch.hub import load_state_dict_from_url\nload_state_dict_from_url('u', check_hash=True)\n"
        self.assertEqual(findings(a__py=ok), [])
        self.assertEqual(findings(a__py=f"import urllib.request\nurllib.request.urlretrieve('{self.URL}', 'x')\n"),
                         [("unverified-download", "medium", 2)])
        self.assertEqual(findings(a__py=f"import hashlib, urllib.request\nurllib.request.urlretrieve('{self.URL}', 'x')\n"), [])

    def test_dockerfile(self):
        self.assertEqual(findings(Dockerfile=f"FROM python\nRUN wget {self.URL}\n"),
                         [("unverified-download", "medium", 2)])


if __name__ == "__main__":
    unittest.main()
