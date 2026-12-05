"""Safe file discovery. Nothing from the scanned project is imported or executed."""
import os
from pathlib import Path

SUFFIXES = {".py", ".ipynb", ".yaml", ".yml"}
SKIP_DIRS = {".git", ".hg", ".svn", ".github", "node_modules", "__pycache__", ".venv", "venv",
             "site-packages", "dist", "build", ".tox", ".mypy_cache", ".pytest_cache"}
TEST_DIRS = {"test", "tests"}
MAX_BYTES = 5 * 1024 * 1024


def is_test_file(relative: Path) -> bool:
    name = relative.name
    return (any(part.lower() in TEST_DIRS for part in relative.parts[:-1])
            or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py")


def find_files(root: Path, include_tests: bool = False):
    """Yield (path, relative path) for files worth reading. Symbolic links are not followed."""
    if root.is_file():
        yield root, Path(root.name)
        return
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(folder) / name
            relative = path.relative_to(root)
            if path.suffix.lower() not in SUFFIXES or path.is_symlink():
                continue
            if not include_tests and is_test_file(relative):
                continue
            yield path, relative


def read_text(path: Path) -> str:
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("file larger than 5 MB")
    return path.read_text(encoding="utf-8-sig", errors="replace")
