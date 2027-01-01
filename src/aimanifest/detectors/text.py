"""Finds models in YAML files and shell scripts, line by line."""
import re

from ..core import known
from .names import (API_URL, FILE_SUFFIXES, HOSTED_ONLY_KEYS, classify, hosted_provider, is_model_key, is_tokenizer_key,
                    unfamiliar)

YAML_PAIR = re.compile(r"""^\s*(?:-\s+)?["']?([\w.-]+)["']?\s*:\s*["']?([^\s"'#]+)["']?\s*(?:#.*)?$""")
# ${MODEL:=name} and ${MODEL:-name}
DEFAULTED = re.compile(r"[$][{]([A-Za-z_][A-Za-z0-9_]*):[=-]([A-Za-z0-9][A-Za-z0-9_./:-]*)[}]")


def scan_yaml(source: str):
    """Return [(line, provider, id, rule)] for 'model-like key: name' lines."""
    found = []
    for number, line in enumerate(source.split("\n"), 1):
        if line.lstrip().startswith("#"):
            continue
        # docker compose: --model ${VLLM_EMBED_MODEL:-BAAI/bge-m3}
        for variable, value in DEFAULTED.findall(line):
            result = (classify(value) or known.match(value) or unfamiliar(value)) if is_model_key(variable) else None
            if result:
                found.append((number, *result, "yaml.default"))
        match = YAML_PAIR.match(line.rstrip("\r"))
        if not match:
            continue
        key = match[1].split(".")[-1]
        result = classify(match[2]) or known.match(match[2])
        if result and (is_model_key(key) or (key in HOSTED_ONLY_KEYS and hosted_provider(result[1]))):
            found.append((number, *result, "yaml.key" + (".reference" if is_tokenizer_key(key) else "")))
    return found


ASSIGNMENT = re.compile(r"""(?<![\w$-])([A-Za-z_]\w*)=(["']?)([A-Za-z0-9][\w./:-]*)\2(?=\s|;|$)""")
OPTION = re.compile(r"""(?<![\w-])(--[\w-]+)(?:\s+|=)["']?([A-Za-z0-9][\w./:-]*)["']?(?=\s|;|$)""")
HF_DOWNLOAD = re.compile(r"""\b(?:huggingface-cli|hf)\s+download\s+["']?([\w.-]+/[\w.-]+)""")
DOWNLOAD = re.compile(r"\b(?:wget|curl)\b")
URL = re.compile(r"""https?://[^\s"'<>|;)]+""")
WEIGHTS = (".safetensors", ".gguf", ".onnx", ".pt", ".pth", ".ckpt", ".nemo", ".tflite")
ARCHIVES = (".tar.gz", ".tar", ".tgz", ".zip")
MODEL_HINT = re.compile(r"model|weight|checkpoint|ckpt", re.IGNORECASE)


YAML_REMOTE = re.compile(r"""^\s*(?:-\s+)?["']?trust_remote_code["']?\s*:\s*(?:true|True|TRUE)\s*(?:#.*)?$""")
# --trust-remote-code, --trust_remote_code=True, trust_remote_code=True; not when set to false
SHELL_REMOTE = re.compile(
    r"""(?<![\w-])(?:--trust[-_]remote[-_]code(?![\w-])(?!(?:\s+|=)["']?(?:[Ff]alse|0)\b)"""
    r"""|trust_remote_code=["']?(?:[Tt]rue|1)\b)""")


def remote_code_lines(source: str, kind: str) -> list[int]:
    """Lines of a YAML or shell file that switch trust_remote_code on."""
    pattern = YAML_REMOTE if kind == "yaml" else SHELL_REMOTE
    found = []
    for number, raw in enumerate(source.split("\n"), 1):
        line = raw.strip() if kind == "shell" else raw.rstrip("\r")
        if kind == "shell":
            if line.startswith(("#", "echo ")):
                continue
            line = line.split(" #")[0]
        if pattern.search(line):
            found.append(number)
    return found


def unpinned_downloads(source: str) -> list[tuple[int, str]]:
    """[(line, model)] for `huggingface-cli download org/name` (or `hf download`) with no --revision.

    The same rule as revision= in Python: without it the files can change between two runs. A command
    continued with a trailing backslash is read as one line, reported at its first line.
    """
    found, lines, number = [], source.split("\n"), 0
    while number < len(lines):
        start, line = number + 1, lines[number].strip()
        while line.endswith("\\") and number + 1 < len(lines):
            number += 1
            line = line[:-1] + " " + lines[number].strip()
        number += 1
        if line.startswith(("#", "echo ")):
            continue
        line = line.split(" #")[0]
        download = HF_DOWNLOAD.search(line)
        if download and not re.search(r"--repo-type[ =]+(?:dataset|space)", line) \
                and not re.search(r"(?<![\w-])--revision(?![\w-])", line):
            found.append((start, download[1]))
    return found


def _from_url(url: str, context: str) -> str | None:
    name = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
    if "$" in name:
        return None
    if name.lower().endswith(WEIGHTS):
        return name
    for suffix in ARCHIVES:
        # an archive counts only when the script, its path or the target folder says it holds a model
        if name.lower().endswith(suffix) and MODEL_HINT.search(context):
            return name[:-len(suffix)]
    return None


CHECKSUM = re.compile(r"\b(?:sha(?:1|224|256|384|512)sum|shasum|md5sum|b2sum|cksum)\b|openssl\s+(?:dgst|sha|md5)"
                      r"|certutil\b.*-hashfile|Get-FileHash|--checksum|--hash\b|\bverify\b", re.IGNORECASE)


def unverified_downloads(source: str, filename: str = "") -> list[tuple[int, str]]:
    """[(line, file)] for `wget`/`curl` of a weight file or model archive in a script that never checks a hash."""
    if CHECKSUM.search(source):
        return []  # somewhere in the script a hash is checked; do not guess which download it covers
    found = []
    for number, raw in enumerate(source.split("\n"), 1):
        line = raw.strip()
        if line.startswith(("#", "echo ")) or not DOWNLOAD.search(line):
            continue
        for url in URL.findall(line):
            name = _from_url(url, f"{filename} {line}")
            if name:
                found.append((number, name))
    return found


def scan_shell(source: str, filename: str):
    """Return [(line, provider, id, rule)] for model downloads and obvious model settings."""
    found = []
    for number, raw in enumerate(source.split("\n"), 1):
        line = raw.strip()
        if line.startswith("#"):
            continue
        hits = {}
        for name in API_URL.findall(line):
            hits[name] = ("google", "shell.api-url")
        for key, value in DEFAULTED.findall(line):
            result = (classify(value) or known.match(value) or unfamiliar(value)) if is_model_key(key) else None
            if result:
                hits[result[1]] = (result[0], "shell.default")
        if line.startswith("echo "):
            line = ""  # printed text is not a use
        if DOWNLOAD.search(line):
            for url in URL.findall(line):
                name = _from_url(url, f"{filename} {line}")
                if name:
                    hits[name] = ("download", "shell.download")
        download = HF_DOWNLOAD.search(line)
        if download and not re.search(r"--repo-type[ =]+(?:dataset|space)", line):
            hits[download[1]] = ("hf-style", "shell.hf-download")
        pairs = [(m[1], m[3], "shell.assignment") for m in ASSIGNMENT.finditer(line)]
        pairs += [(m[1], m[2], "shell.option") for m in OPTION.finditer(line)]
        for key, value, rule in pairs:
            if not is_model_key(key) or value.lower().endswith(FILE_SUFFIXES):
                continue
            result = classify(value) or known.match(value)
            if result is None and re.fullmatch(r"(?=.*\d)[A-Za-z][\w.]*-[\w.-]*\w", value):
                result = ("unknown", value)  # e.g. model="my-net_7b_stage3"
            if result:
                hits[result[1]] = (result[0], rule)
        found += [(number, provider, model_id, rule) for model_id, (provider, rule) in hits.items()]
    return found
