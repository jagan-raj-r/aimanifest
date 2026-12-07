"""Hostile or broken answers and cache files for --online. No test here uses the network."""
import http.client
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from aimanifest.enrich import huggingface

SHA = "0123456789abcdef0123456789abcdef01234567"
NOW = 1_000_000.0


def http_error(code):
    return urllib.error.HTTPError(huggingface.API, code, "x", {}, io.BytesIO(b""))


class Opener:
    def __init__(self, outcome):
        self.outcome = outcome

    def open(self, request, timeout=None):
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


class FetchErrorsTest(unittest.TestCase):
    def fetch_with(self, outcome):
        with mock.patch.object(huggingface.urllib.request, "build_opener", lambda *a: Opener(outcome)):
            return huggingface.fetch("org/a")

    def test_protocol_errors_are_a_failed_lookup_not_a_crash(self):
        for error in (http.client.IncompleteRead(b"x"), http.client.BadStatusLine("x"),
                      http.client.RemoteDisconnected("x"), ConnectionResetError(), TimeoutError()):
            with self.assertRaises(huggingface.Unavailable, msg=repr(error)):
                self.fetch_with(error)

    def test_only_401_and_404_mean_not_found(self):
        self.assertEqual(self.fetch_with(http_error(404)), {"status": "not-found"})
        self.assertEqual(self.fetch_with(http_error(401)), {"status": "not-found"})
        for code in (403, 500, 503):
            with self.assertRaises(huggingface.Unavailable, msg=code):
                self.fetch_with(http_error(code))
        with self.assertRaises(huggingface.RateLimited):
            self.fetch_with(http_error(429))


class CacheTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "cache.json"

    def load(self, document):
        self.path.write_text(json.dumps(document), encoding="utf-8")
        return huggingface._load_cache(self.path, NOW)

    def test_a_cache_file_with_wrong_types_is_ignored_entry_by_entry(self):
        found = {"status": "found", "id": "org/a", "license": "mit", "custom": False, "licenseLink": None,
                 "sha": SHA, "gated": False, "baseModels": []}
        cache = self.load({"good": {"at": NOW - 5, "info": found},
                           "bad-at": {"at": "yesterday", "info": found},
                           "bool-at": {"at": True, "info": found},
                           "future": {"at": NOW + 10_000, "info": found},
                           "bad-info": {"at": NOW, "info": "found"},
                           "bad-status": {"at": NOW, "info": {"status": 5}},
                           "missing": {"info": found}})
        self.assertEqual(list(cache), ["good"])
        for text in ("[1, 2]", "null", "5", "{"):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(huggingface._load_cache(self.path, NOW), {})

    def test_fields_read_back_from_the_cache_are_cleaned(self):
        evil = {"status": "found", "id": ["x"], "license": {"a": 1}, "custom": "yes", "licenseLink": "javascript:x",
                "sha": "not-a-sha", "gated": "maybe", "baseModels": "org/x"}
        info = self.load({"m": {"at": NOW, "info": evil}})["m"]["info"]
        self.assertEqual(info, {"status": "found", "id": None, "license": None, "custom": False,
                                "licenseLink": None, "sha": None, "gated": False, "baseModels": []})

    def test_a_custom_license_link_survives_the_cache(self):
        saved = {"status": "found", "id": "o/a", "license": "terms-x", "custom": True,
                 "licenseLink": "https://example.com/terms", "sha": SHA, "gated": True, "baseModels": ["o/b"]}
        self.assertEqual(self.load({"m": {"at": NOW, "info": saved}})["m"]["info"], saved)

    def test_a_save_leaves_no_temporary_file_and_is_readable(self):
        huggingface._save_cache(self.path, {"m": {"at": NOW, "info": {"status": "not-found"}}})
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["cache.json"])
        self.assertIn("m", huggingface._load_cache(self.path, NOW))

    def test_a_failed_save_cleans_up_and_is_not_an_error(self):
        with mock.patch.object(os, "replace", side_effect=PermissionError("denied")):
            huggingface._save_cache(self.path, {})
        self.assertEqual(list(self.path.parent.iterdir()), [])

    def test_no_home_folder_means_no_cache_not_a_crash(self):
        env = {k: v for k, v in os.environ.items() if k not in ("AIMANIFEST_CACHE_DIR", "LOCALAPPDATA", "XDG_CACHE_HOME")}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(Path, "home", side_effect=RuntimeError("no home")):
            self.assertIsNone(huggingface.cache_file())
        calls = []
        with mock.patch.object(huggingface, "cache_file", return_value=None):
            answers, _ = huggingface.lookup(["org/a"], ask=lambda n: calls.append(n) or {"status": "not-found"})
        self.assertEqual((answers, calls), ({"org/a": {"status": "not-found"}}, ["org/a"]))


class UpdateScriptTest(unittest.TestCase):
    def setUp(self):
        import sys
        tools = str(Path(__file__).resolve().parent.parent / "tools")
        sys.path.insert(0, tools)
        self.addCleanup(sys.path.remove, tools)
        import fetch_page
        self.fetch_page = fetch_page

    def test_only_https_is_fetched_and_only_https_redirects_are_followed(self):
        import urllib.request
        with self.assertRaises(ValueError):
            self.fetch_page.fetch_page("file:///etc/passwd", 5)
        with self.assertRaises(ValueError):
            self.fetch_page.fetch_page("http://example.com/x", 5)
        handler = self.fetch_page._HttpsOnly()
        request = urllib.request.Request("https://example.com/a")
        for url in ("http://example.com/x", "file:///etc/passwd", "ftp://example.com/x"):
            self.assertIsNone(handler.redirect_request(request, None, 302, "x", {}, url), url)
        self.assertIsNotNone(handler.redirect_request(request, None, 302, "x", {}, "https://example.org/x"))

    def test_a_page_over_the_limit_is_refused(self):
        class Body:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, count):
                return b"x" * count

        with mock.patch.object(self.fetch_page.urllib.request, "build_opener", lambda *a: Opener(Body())):
            with self.assertRaises(ValueError):
                self.fetch_page.fetch_page("https://example.com/big", 5)


if __name__ == "__main__":
    unittest.main()
