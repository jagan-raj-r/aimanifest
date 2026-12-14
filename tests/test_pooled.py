"""The pooled benchmark's arithmetic and its registry. No repository is scanned here."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

BENCHMARK = Path(__file__).resolve().parent.parent / "benchmark"


def load_pooled():
    sys.path.insert(0, str(BENCHMARK))
    try:
        spec = importlib.util.spec_from_file_location("pooled", BENCHMARK / "pooled.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(BENCHMARK))


class PooledTest(unittest.TestCase):
    def test_totals_add_up_across_repositories(self):
        pooled = load_pooled()
        rows = [{"found": 8, "required": 10, "wrong": 0, "categories": {"hosted / python": [8, 10]}},
                {"found": 5, "required": 10, "wrong": 5, "categories": {"hosted / python": [5, 10]}},
                {"name": "x", "missing": True}]
        total = pooled.totals(rows)
        self.assertEqual((total["found"], total["required"], total["wrong"]), (13, 20, 5))
        self.assertAlmostEqual(total["recall"], 65.0)
        self.assertAlmostEqual(total["precision"], 100 * 13 / 18)
        self.assertAlmostEqual(total["macro_recall"], 65.0)
        self.assertEqual(total["categories"], {"hosted / python": [13, 20]})

    def test_every_registered_key_exists_and_every_key_is_registered(self):
        registered = {item["key"] for item in json.loads((BENCHMARK / "registry.json").read_text("utf-8"))["repositories"]}
        on_disk = {f"{folder.name}/{key.name}" for folder in (BENCHMARK / "keys", BENCHMARK / "keys-holdout")
                   for key in folder.glob("*.json")}
        self.assertEqual(registered, on_disk)

    def test_labels_name_repositories_that_have_keys(self):
        repos = {json.loads(k.read_text("utf-8"))["repo"] for folder in ("keys", "keys-holdout")
                 for k in (BENCHMARK / folder).glob("*.json")}
        labels = json.loads((BENCHMARK / "extras-labels.json").read_text("utf-8"))["labels"]
        self.assertTrue(set(labels) <= repos)
        self.assertTrue(all(v in ("real", "not-model") for names in labels.values() for v in names.values()))


if __name__ == "__main__":
    unittest.main()
