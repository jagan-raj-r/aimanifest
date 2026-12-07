"""Safe file discovery. Nothing from the scanned project is imported or executed."""
import os
from pathlib import Path

SOURCE_SUFFIXES = {".py", ".ipynb", ".yaml", ".yml", ".sh"}
# model weight files are listed by name and size only; they are never opened
WEIGHT_SUFFIXES = {".safetensors", ".gguf", ".onnx", ".pt", ".pth", ".ckpt", ".nemo", ".tflite", ".mlmodel"}
SKIP_DIRS = {".git", ".hg", ".svn", ".github", "node_modules", "__pycache__", ".venv", "venv",
             "site-packages", "dist", "build", ".tox", ".mypy_cache", ".pytest_cache"}
TEST_DIRS = {"test", "tests"}
MAX_BYTES = 5 * 1024 * 1024
# a Python file is turned into a tree that takes about 200 times its size, and files this large are
# nearly always generated data
MAX_PYTHON_BYTES = 2 * 1024 * 1024


def is_test_file(relative: Path) -> bool:
    name = relative.name
    return (any(part.lower() in TEST_DIRS for part in relative.parts[:-1])
            or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py")


def is_weight_file(path: Path) -> bool:
    name = path.name.lower()
    # .bin is used for many things, so only the usual Hugging Face weight names count
    return (path.suffix.lower() in WEIGHT_SUFFIXES
            or (name.endswith(".bin") and name.startswith(("pytorch_model", "diffusion_pytorch_model"))))


def find_files(root: Path, include_tests: bool = False):
    """Yield (path, relative path) for files of interest. Symbolic links are not followed."""
    if root.is_file():
        yield root, Path(root.name)
        return
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(folder) / name
            relative = path.relative_to(root)
            try:
                if path.is_symlink() or not (path.suffix.lower() in SOURCE_SUFFIXES or is_weight_file(path)):
                    continue
            except OSError:
                continue  # an entry that cannot be inspected is left out rather than stopping the scan
            if not include_tests and is_test_file(relative):
                continue
            yield path, relative


def read_text(path: Path) -> str:
    limit = MAX_PYTHON_BYTES if path.suffix.lower() == ".py" else MAX_BYTES
    if path.stat().st_size > limit:
        raise ValueError(f"file larger than {limit // (1024 * 1024)} MB")
    return path.read_text(encoding="utf-8-sig", errors="replace")
