import copy
import json
import sys
import tempfile
import unittest
from importlib import resources
from pathlib import Path

from aimanifest import data
from aimanifest.core import known

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import modeldata  # noqa: E402  (the updaters' helper, after the path setup)

try:
    import jsonschema
except ImportError:  # the validator ships with the dev extra; without it these checks are skipped
    jsonschema = None

GOOD = {
    "schema_version": 1,
    "checked": {"names": "2026-12-18", "retirements": "2026-12-18"},
    "sources": {"names": ["https://example.org/names"], "retirements": {"openai": ["https://example.org/old"]}},
    "models": {
        "gpt-4o": {"provider": "openai", "tier": "official", "status": "deprecated", "shutdown": "2027-01-14",
                   "replacement": "gpt-5 or gpt-5-mini"},
        "ada": {"provider": "openai", "tier": "lifecycle", "status": "deprecated", "redirect": "babbage-002"},
        "deep-thing": {"provider": "deepseek", "tier": "community"},
    },
}


def broken(**changes):
    """GOOD with one change: a (path, value) pair, where a value of None removes the key."""
    document = copy.deepcopy(GOOD)
    for path, value in changes.items():
        *parents, last = path.split("__")
        target = document
        for key in parents:
            target = target[key.replace("_", "-")] if key.replace("_", "-") in target else target[key]
        if value is None:
            del target[last]
        else:
            target[last] = value
    return document


def with_model(name, record):
    document = copy.deepcopy(GOOD)
    document["models"][name] = record
    return document


BAD = {
    "wrong version": broken(schema_version=2),
    "extra top-level key": {**GOOD, "extra": 1},
    "no check date": broken(checked__names="soon"),
    "http source": broken(sources__names=["http://example.org"]),
    "no retirement sources": broken(sources__retirements={}),
    "upper-case name": with_model("GPT-5", {"provider": "openai", "tier": "official"}),
    "name with a space": with_model("gpt 5", {"provider": "openai", "tier": "official"}),
    "unknown field": with_model("x-1", {"provider": "openai", "tier": "official", "colour": "red"}),
    "bad tier": with_model("x-1", {"provider": "openai", "tier": "famous"}),
    "bad provider": with_model("x-1", {"provider": "Open AI", "tier": "official"}),
    "bad status": with_model("x-1", {"provider": "openai", "tier": "official", "status": "gone"}),
    "date without a status": with_model("x-1", {"provider": "openai", "tier": "official", "shutdown": "2027-01-01"}),
    "lifecycle tier without a status": with_model("x-1", {"provider": "openai", "tier": "lifecycle"}),
    "impossible date": with_model("x-1", {"provider": "openai", "tier": "official", "status": "deprecated",
                                          "shutdown": "2027-02-30"}),
    "date in another form": with_model("x-1", {"provider": "openai", "tier": "official", "status": "deprecated",
                                               "shutdown": "Jan 14, 2027"}),
    "deprecated, provider without a source": with_model("x-1", {"provider": "mistral", "tier": "official",
                                                                "status": "deprecated"}),
    "control character": with_model("x-1", {"provider": "openai", "tier": "official", "status": "deprecated",
                                            "replacement": "gpt\x1b[31m"}),
    "no models": broken(models={}),
}


# rules a JSON Schema cannot state: a real calendar date, and a source for each provider with deprecations
ONLY_THE_VALIDATOR = {"impossible date", "deprecated, provider without a source"}


class ValidateTest(unittest.TestCase):
    def test_a_good_document_passes(self):
        self.assertEqual(data.validate(GOOD), [])

    def test_each_kind_of_damage_is_found(self):
        for label, document in BAD.items():
            with self.subTest(label):
                self.assertTrue(data.validate(document), label)

    def test_not_an_object(self):
        for value in (None, [], "text", 3):
            self.assertTrue(data.validate(value))

    @unittest.skipIf(jsonschema is None, "needs the jsonschema package (pip install -e .[dev])")
    def test_json_schema_agrees_with_the_validator(self):
        schema = json.loads(resources.files("aimanifest.data").joinpath("models.schema.json").read_text("utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        check = jsonschema.Draft202012Validator(schema)
        self.assertEqual(list(check.iter_errors(GOOD)), [])
        for label, document in BAD.items():
            with self.subTest(label):
                if label not in ONLY_THE_VALIDATOR:
                    self.assertTrue(list(check.iter_errors(document)), label)

    @unittest.skipIf(jsonschema is None, "needs the jsonschema package (pip install -e .[dev])")
    def test_shipped_file_matches_the_json_schema(self):
        schema = json.loads(resources.files("aimanifest.data").joinpath("models.schema.json").read_text("utf-8"))
        errors = list(jsonschema.Draft202012Validator(schema).iter_errors(known.data()))
        self.assertEqual([e.message[:120] for e in errors[:5]], [])


class ShippedFileTest(unittest.TestCase):
    def test_shipped_file_follows_the_rules(self):
        self.assertEqual(data.validate(known.data())[:5], [])

    def test_lifecycle_models_are_never_known_names(self):
        models = known.data()["models"]
        only = [name for name, record in models.items() if record["tier"] == "lifecycle"]
        self.assertGreater(len(only), 20)
        for name in only[:50]:
            self.assertIsNone(known.level(name), name)

    def test_every_deprecated_model_has_a_provider_with_a_source(self):
        document = known.data()
        covered = set(document["sources"]["retirements"])
        for name, record in document["models"].items():
            if record.get("status"):
                self.assertIn(record["provider"], covered, name)

    def test_one_model_per_line(self):
        """So that a refresh shows up as a readable diff."""
        lines = resources.files("aimanifest.data").joinpath("models.json").read_text("utf-8").splitlines()
        start = lines.index('"models": {')
        for line in lines[start + 1:-2]:
            self.assertTrue(line.startswith('"') and line.count('": {') == 1 and line.rstrip(",").endswith("}"), line)


class CombineTest(unittest.TestCase):
    SOURCES = GOOD["sources"]
    CHECKED = GOOD["checked"]

    def combine(self, names, lifecycle):
        return modeldata.combine(names, lifecycle, self.SOURCES, self.CHECKED)

    def test_names_and_dates_are_joined_into_one_record(self):
        document = self.combine({"gpt-4o": ("official", "openai"), "deep-thing": ("community", "deepseek")},
                                {"openai": {"gpt-4o": {"shutdown": "2027-01-14"}, "ada": {"redirect": "babbage-002"}}})
        self.assertEqual(document["models"], {
            "ada": {"provider": "openai", "tier": "lifecycle", "status": "deprecated", "redirect": "babbage-002"},
            "deep-thing": {"provider": "deepseek", "tier": "community"},
            "gpt-4o": {"provider": "openai", "tier": "official", "status": "deprecated", "shutdown": "2027-01-14"}})
        self.assertEqual(data.validate(document), [])

    def test_a_page_can_name_the_provider_a_community_list_did_not(self):
        document = self.combine({"babbage-002": ("community", "unknown")},
                                {"openai": {"babbage-002": {"shutdown": "2026-09-28"}}})
        self.assertEqual(document["models"]["babbage-002"]["provider"], "openai")
        self.assertEqual(document["models"]["babbage-002"]["tier"], "community")

    def test_a_real_disagreement_stops_the_run(self):
        with self.assertRaises(SystemExit):
            self.combine({"gpt-4o": ("official", "anthropic")}, {"openai": {"gpt-4o": {}}})
        with self.assertRaises(SystemExit):
            self.combine({}, {"openai": {"x-1": {}}, "anthropic": {"x-1": {}}})

    def test_each_part_survives_the_other_being_rebuilt(self):
        names = {"gpt-4o": ("official", "openai"), "deep-thing": ("community", "deepseek")}
        life = {"openai": {"gpt-4o": {"shutdown": "2027-01-14"}, "ada": {"redirect": "babbage-002"}}}
        document = self.combine(names, life)
        self.assertEqual(modeldata.names_of(document), names)
        self.assertEqual(modeldata.lifecycle_of(document), life)
        self.assertEqual(self.combine(modeldata.names_of(document), modeldata.lifecycle_of(document)), document)


class SaveTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        original = modeldata.PATH
        self.addCleanup(setattr, modeldata, "PATH", original)
        modeldata.PATH = Path(folder.name) / "models.json"

    def test_a_saved_file_reads_back_the_same(self):
        modeldata.save(GOOD)
        self.assertEqual(modeldata.load(), GOOD)

    def test_an_invalid_document_is_not_written(self):
        with self.assertRaises(SystemExit):
            modeldata.save(BAD["upper-case name"])
        self.assertFalse(modeldata.PATH.exists())

    def test_a_big_drop_is_refused_unless_allowed(self):
        many = copy.deepcopy(GOOD)
        many["models"].update({f"m-{i}": {"provider": "deepseek", "tier": "community"} for i in range(100)})
        modeldata.save(many)
        with self.assertRaises(SystemExit):
            modeldata.save(GOOD, previous=many)
        modeldata.save(GOOD, previous=many, allow_shrink=True)
        self.assertEqual(modeldata.load(), GOOD)


class OllamaListTest(unittest.TestCase):
    def test_library_page_gives_names(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import update_models
        page = "".join(f'<a href="/library/m{i}-x"></a>' for i in range(160)) + '<a href="/library/llama3.1"></a>'
        found = update_models.ollama({"ollama_library.html": page})
        self.assertEqual(found["llama3.1"], "ollama")
        self.assertEqual(len(found), 161)
        with self.assertRaises(SystemExit):
            update_models.ollama({"ollama_library.html": "<html>changed</html>"})


if __name__ == "__main__":
    unittest.main()
