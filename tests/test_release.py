import tomllib
import unittest
from pathlib import Path

import aimanifest

ROOT = Path(__file__).parent.parent


class ReleaseTest(unittest.TestCase):
    def test_version_matches_the_package_metadata(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(project["version"], aimanifest.__version__)

    def test_data_files_are_listed_for_the_package(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        for name in ("retirements.json", "known_models.json"):
            self.assertIn(name, text)
            self.assertTrue(list((ROOT / "src").rglob(name)), name)


if __name__ == "__main__":
    unittest.main()
