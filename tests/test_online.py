"""Online lookup tests. No test here uses the network."""
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path

from aimanifest.core.scanner import scan
from aimanifest.enrich import huggingface
from aimanifest.output import cyclonedx, terminal

SHA = "0123456789abcdef0123456789abcdef01234567"


class ParseTest(unittest.TestCase):
    def test_fields(self):
        info = huggingface.parse({"id": "org/a", "sha": SHA, "gated": "manual",
                                  "cardData": {"license": "llama3.3", "base_model": ["org/base"]}})
        self.assertEqual(info, {"status": "found", "id": "org/a", "license": "llama3.3", "sha": SHA,
                                "custom": False, "licenseLink": None, "gated": True, "baseModels": ["org/base"]})

    def test_tags_other_license_and_bad_types(self):
        self.assertEqual(huggingface.parse({"tags": ["license:mit"], "gated": False})["license"], "mit")
        other = huggingface.parse({"cardData": {"license": "other", "license_name": "qwen-research"}})
        self.assertEqual(other["license"], "qwen-research")
        self.assertEqual(huggingface.parse({"cardData": {"license_name": "some-terms"}})["license"], "some-terms")
        odd = huggingface.parse({"sha": "nope", "cardData": ["x"], "tags": 3})
        self.assertEqual((odd["license"], odd["sha"], odd["baseModels"]), (None, None, []))

    def test_custom_license_link(self):
        def card(link):
            return huggingface.parse({"cardData": {"license": "other", "license_name": "x1", "license_link": link}})
        self.assertEqual(card("https://example.com/terms")["licenseLink"], "https://example.com/terms")
        for bad in ("LICENSE", "http://example.com/a", "https://a b", "javascript:alert(1)"):
            self.assertEqual((card(bad)["custom"], card(bad)["licenseLink"]), (True, None))

    def test_redirects_may_not_leave_hugging_face(self):
        handler = huggingface._StayOnHost()
        request = urllib.request.Request(huggingface.API + "gpt2")
        for url in ("https://example.com/x", "http://huggingface.co/x"):
            self.assertIsNone(handler.redirect_request(request, None, 307, "", {}, url))
        self.assertIsNotNone(handler.redirect_request(request, None, 307, "", {}, huggingface.API + "org/gpt2"))


class LookupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "project"
        self.root.mkdir()
        self.cache = Path(folder.name) / "cache" / "hf.json"
        self.asked = []

    def ask(self, name):
        self.asked.append(name)
        if name == "org/missing":
            return {"status": "not-found"}
        if name == "org/offline":
            raise huggingface.Unavailable("URLError")
        return huggingface.parse({"id": name, "sha": SHA, "cardData": {"license": "mit", "base_model": "org/base"}})

    def test_report_and_cache(self):
        (self.root / "a.py").write_text('''
a = AutoModel.from_pretrained("org/good")
b = AutoModel.from_pretrained("org/missing")
c = AutoModel.from_pretrained("org/offline")
d = "x"; model = "gpt-4o"
''', encoding="utf-8")
        result = scan(self.root)
        huggingface.enrich(result, ask=self.ask, path=self.cache, now=1000.0)
        self.assertEqual(sorted(self.asked), ["org/good", "org/missing", "org/offline"])
        shown = terminal.render(result, plain=True)
        for expected in ("LICENSE", "mit", SHA[:7], "not found", "not checked", "org/good  <-  org/base",
                         f"org/good: current version {SHA}", "1 of 3 huggingface name(s) found"):
            self.assertIn(expected, shown)
        good = next(c for c in json.loads(cyclonedx.render(result))["components"] if c["name"] == "good")
        self.assertEqual((good["version"], good["licenses"]), (SHA, [{"license": {"id": "MIT"}}]))
        # answers come from the cache; only the failed one is asked again
        self.assertIn("Sent to huggingface.co: 3 name(s); answered from the local cache: 0", result.online_note)
        self.asked.clear()
        again = scan(self.root)
        huggingface.enrich(again, ask=self.ask, path=self.cache, now=2000.0)
        self.assertIn("Sent to huggingface.co: 1 name(s); answered from the local cache: 2", again.online_note)
        self.assertEqual(self.asked, ["org/offline"])
        self.asked.clear()
        huggingface.lookup(["org/good"], ask=self.ask, path=self.cache, now=1000.0 + 8 * 86400)
        self.assertEqual(self.asked, ["org/good"])

    def test_license_warnings(self):
        licenses = {"org/nc": "cc-by-nc-sa-4.0", "org/none": None, "org/free": "apache-2.0", "org/ncsa": "ncsa"}
        (self.root / "a.py").write_text(
            "".join(f'AutoModel.from_pretrained("{n}", revision="{SHA}")\n' for n in [*licenses, "org/missing"]),
            encoding="utf-8")

        def ask(name):
            if name == "org/missing":
                return {"status": "not-found"}
            return huggingface.parse({"id": name, "cardData": {"license": licenses[name]}})

        result = scan(self.root)
        self.assertEqual(result.findings, [])  # nothing is claimed without the lookup
        huggingface.enrich(result, ask=ask, path=self.cache)
        self.assertEqual([(f.rule, f.model) for f in result.findings],
                         [("no-license", "org/none"), ("noncommercial-license", "org/nc")])
        self.assertIn("org/nc: cc-by-nc-sa-4.0", terminal.render(result, plain=True))

    def test_custom_license_is_not_taken_as_safe(self):
        (self.root / "a.py").write_text(f'AutoModel.from_pretrained("org/own", revision="{SHA}")', encoding="utf-8")

        def ask(name):
            return huggingface.parse({"id": name, "cardData": {
                "license": "other", "license_name": "a-very-long-license-name-of-the-authors-own-terms"}})

        result = scan(self.root)
        huggingface.enrich(result, ask=ask, path=self.cache)
        self.assertEqual([f.rule for f in result.findings], ["custom-license"])
        shown = terminal.render(result, plain=True)
        self.assertIn("a-very-long-license-name-of-the-authors-own-terms (custom)", shown)
        self.assertIn("terms: https://huggingface.co/org/own", shown)

    def test_stops_when_rate_limited_and_survives_a_damaged_cache(self):
        self.cache.parent.mkdir()
        self.cache.write_text("not json", encoding="utf-8")

        def limited(name):
            raise huggingface.RateLimited("HTTP 429")

        answers, reason = huggingface.lookup([f"org/m{i}" for i in range(50)], ask=limited, path=self.cache)
        self.assertEqual(answers, {})
        self.assertIn("slow down", reason)

    def test_odd_names_are_never_sent(self):
        huggingface.lookup(["../etc", "a/b/c", "org/x?token=1", "org/y:free", "org/..z"], ask=self.ask, path=self.cache)
        self.assertEqual(self.asked, [])

    def test_a_normal_scan_has_no_online_columns(self):
        (self.root / "a.py").write_text('m = AutoModel.from_pretrained("org/good")\n', encoding="utf-8")
        shown = terminal.render(scan(self.root))
        self.assertNotIn("License", shown)
        self.assertIn("Add --online", shown)


if __name__ == "__main__":
    unittest.main()
