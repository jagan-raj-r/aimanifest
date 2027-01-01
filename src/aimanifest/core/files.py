"""Safe file discovery. Nothing from the scanned project is imported or executed."""
import codecs
import os
import stat
from pathlib import Path

JS_SUFFIXES = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts"}
# declaration files, minified code and bundles hold no settings of the project
JS_SKIP = (".d.ts", ".min.js", ".bundle.js", ".chunk.js")
SOURCE_SUFFIXES = {".py", ".ipynb", ".yaml", ".yml", ".sh"} | JS_SUFFIXES
# model weight files are listed by name and size only; they are never opened
WEIGHT_SUFFIXES = {".safetensors", ".gguf", ".onnx", ".pt", ".pth", ".ckpt", ".nemo", ".tflite", ".mlmodel"}
SKIP_DIRS = {".git", ".hg", ".svn", ".github", "node_modules", "__pycache__", ".venv", "venv",
             "site-packages", "dist", "build", ".tox", ".mypy_cache", ".pytest_cache"}
# folders that never hold project code are skipped without being listed in the report
UNLISTED_DIRS = {".git", ".hg", ".svn", "__pycache__"}
# code in these languages is not read yet; the report counts such files so that a blind spot is never silent
UNREAD_LANGUAGES = {
    ".java": "Java", ".kt": "Kotlin", ".cs": "C#", ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP",
    ".swift": "Swift", ".scala": "Scala", ".cpp": "C++", ".cc": "C++", ".c": "C", ".dart": "Dart",
}
TEST_DIRS = {"test", "tests", "__tests__"}
MAX_BYTES = 5 * 1024 * 1024
# JSON that is data or a lock file, not settings; large JSON files are nearly always data too
NOT_SETTINGS = ("lock", ".min.", "tsconfig", "package.json")
MAX_JSON_BYTES = 1024 * 1024
# a Python file is turned into a tree that takes about 20 times its size, and files this large are
# nearly always generated data
MAX_PYTHON_BYTES = 2 * 1024 * 1024


def is_test_file(relative: Path) -> bool:
    name = relative.name
    return (any(part.lower() in TEST_DIRS for part in relative.parts[:-1])
            or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"
            or ".test." in name or ".spec." in name)


def is_env_file(name: str) -> bool:
    """.env, .env.example, .env.local, example.env ... (a file the project uses to set its environment)."""
    name = name.lower()
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


def is_dockerfile(name: str) -> bool:
    name = name.lower()
    return name in ("dockerfile", "containerfile") or name.startswith(("dockerfile.", "containerfile.")) \
        or name.endswith((".dockerfile", ".containerfile"))


def is_settings_json(name: str) -> bool:
    name = name.lower()
    return name.endswith(".json") and not any(word in name for word in NOT_SETTINGS)


def is_toml(name: str) -> bool:
    return name.lower().endswith(".toml")


def is_settings_file(path: Path) -> bool:
    """.env files, TOML and JSON settings, Dockerfiles: read only under model keys."""
    name = path.name
    return is_env_file(name) or is_dockerfile(name) or is_toml(name) or is_settings_json(name)


def is_weight_file(path: Path) -> bool:
    name = path.name.lower()
    # .bin is used for many things, so only the usual Hugging Face weight names count
    return (path.suffix.lower() in WEIGHT_SUFFIXES
            or (name.endswith(".bin") and name.startswith(("pytorch_model", "diffusion_pytorch_model"))))


REPLACEMENT = chr(0xFFFD)
REPARSE_POINT = 0x400  # Windows: a junction or another kind of redirect


def _link_kind(info: os.stat_result) -> str | None:
    """What kind of link an entry is, from lstat. Windows junctions are not symbolic links."""
    if stat.S_ISLNK(info.st_mode):
        return "symbolic link"
    if getattr(info, "st_file_attributes", 0) & REPARSE_POINT:
        return "junction or reparse point"
    return None


def readable(name: str) -> str:
    """A file name for the report. A name that is not valid UTF-8 reaches Python as lone surrogates,
    which no JSON or terminal can carry, so each is shown as the replacement character."""
    return "".join(REPLACEMENT if 0xD800 <= ord(c) <= 0xDFFF else c for c in name)


def find_files(root: Path, include_tests: bool = False, note=None, ignored=None, unread=None):
    """Yield (path, relative path) for files of interest.

    Nothing is followed through a link. What is left out because it could not be inspected, was a link,
    or was not a regular file is passed to `note(name, reason)`; folders skipped by name go to `ignored`.
    Files in a language that is not read yet are counted by language in `unread`.
    """
    note = note or (lambda name, reason: None)
    ignored = ignored if ignored is not None else []
    unread = unread if unread is not None else {}
    if root.is_file():
        yield root, Path(root.name)
        return

    def count_unread(path: Path, relative: Path):
        language = UNREAD_LANGUAGES.get(path.suffix.lower())
        if language and (include_tests or not is_test_file(relative)):
            unread[language] = unread.get(language, 0) + 1

    def refused(error):  # os.walk could not list a folder
        note(readable(Path(error.filename or root).relative_to(root).as_posix()) if error.filename else ".",
             f"folder could not be read ({type(error).__name__})")

    for folder, dirs, files in os.walk(root, followlinks=False, onerror=refused):
        keep = []
        for d in sorted(dirs):
            relative = readable((Path(folder) / d).relative_to(root).as_posix())
            if d in SKIP_DIRS:
                if d not in UNLISTED_DIRS:
                    ignored.append(relative)
                continue
            try:
                kind = _link_kind((Path(folder) / d).lstat())
            except OSError as error:
                note(relative, f"folder could not be inspected ({type(error).__name__})")
                continue
            if kind:
                note(relative, f"{kind} to a folder, not followed")
            else:
                keep.append(d)
        dirs[:] = keep
        for name in sorted(files):
            path = Path(folder) / name
            relative = path.relative_to(root)
            if not (path.suffix.lower() in SOURCE_SUFFIXES or is_weight_file(path) or is_settings_file(path)):
                count_unread(path, relative)
                continue
            if path.suffix.lower() in JS_SUFFIXES and name.lower().endswith(JS_SKIP):
                continue
            if not include_tests and is_test_file(relative):
                continue
            try:
                info = path.lstat()
            except OSError as error:
                note(readable(relative.as_posix()), f"could not be inspected ({type(error).__name__})")
                continue
            kind = _link_kind(info)
            if kind:
                note(readable(relative.as_posix()), f"{kind}, not followed")
            elif not stat.S_ISREG(info.st_mode):
                note(readable(relative.as_posix()), "not a regular file")
            elif path.suffix.lower() == ".json" and info.st_size > MAX_JSON_BYTES:
                continue
            else:
                yield path, relative


def read_text(path: Path) -> str:
    limit = MAX_PYTHON_BYTES if path.suffix.lower() == ".py" else MAX_BYTES
    if path.stat().st_size > limit:
        raise ValueError(f"file larger than {limit // (1024 * 1024)} MB")
    data = path.read_bytes()
    for mark, name in ((codecs.BOM_UTF32_LE, "UTF-32"), (codecs.BOM_UTF32_BE, "UTF-32"),
                       (codecs.BOM_UTF16_LE, "UTF-16"), (codecs.BOM_UTF16_BE, "UTF-16")):
        if data.startswith(mark):  # PowerShell's `>` writes UTF-16; the reader would see only noise
            raise ValueError(f"unsupported encoding ({name}); save the file as UTF-8")
    # the same newline handling as reading in text mode: \r\n and \r both become \n
    return data.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
