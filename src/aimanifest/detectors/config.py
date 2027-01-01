"""Finds models in settings files: .env, TOML, JSON and Dockerfiles.

Only a value under a key that names a model is read (model, llm_model, ModelId, deployment_name ...). The
rest of the text is never searched, because settings files are full of names that nothing uses.
"""
import json
import re
import tomllib

from ..core import known
from .names import (CLEAR_KEY, FILE_SUFFIXES, HOSTED_ONLY_KEYS, MAX_NAME, PLACEHOLDERS, classify, hosted_provider,
                    is_model_key, is_non_model, is_tokenizer_key, plain_name, unfamiliar)
from .text import scan_shell

ENV_LINE = re.compile(r"""^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(.*?)\s*$""")
CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


SETTINGS_WORDS = ("setting", "config", "secret", "credential")


def is_settings_name(filename: str) -> bool:
    """appsettings.json, config.json, testsettings.json: a file the project reads its settings from. Other
    JSON (a recorded response, a sample, a table) only mentions what it holds."""
    return any(word in filename.lower() for word in SETTINGS_WORDS)


SETTINGS_FOLDERS = ("config", "configs", "conf", "settings", "setting")
# keys of a settings file that name the pretrained model a setup is built on; the value is a mention, because
# the same key in a Hugging Face config.json names an architecture rather than a model that is called
BASE_KEYS = ("model_type", "base_model", "base_model_name", "pretrained_model", "pretrained_model_name",
             "backbone", "backbone_name")


def is_settings_path(path: str) -> bool:
    """A settings file by its name, or by sitting in a folder called config, configs or settings."""
    folders = [part.lower() for part in path.replace("\\", "/").split("/")[:-1]]
    return is_settings_name(path.replace("\\", "/").rsplit("/", 1)[-1]) or any(f in SETTINGS_FOLDERS for f in folders)


def _snake(key: str) -> str:
    """ModelId and modelName are written model_id and model_name by the key rules."""
    return CAMEL.sub("_", key).replace("-", "_").lower()


def _result(key: str, value) -> tuple[str, str, bool] | None:
    """(provider, id, only a mention) when `value` under `key` is a model name."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if (not value or len(value) > MAX_NAME or "$" in value or "{{" in value or "<" in value
            or any(part.lower().startswith(PLACEHOLDERS) for part in re.split(r"[/:]", value))
            or value.lower().endswith(FILE_SUFFIXES)
            or is_non_model(value)):
        return None
    name = _snake(key)
    if name in HOSTED_ONLY_KEYS:
        result = classify(value)
        result = result if result and hosted_provider(result[1]) else None
    elif name in BASE_KEYS:
        result = classify(value) or known.match(value) or plain_name(value, strict=True)
        return (*result, True) if result else None
    elif is_model_key(name):
        result = classify(value) or known.match(value) or (unfamiliar(value) if CLEAR_KEY.search(name) else None)
    else:
        return None
    return (*result, is_tokenizer_key(name)) if result else None


def scan_env(source: str):
    """[(line, provider, id, rule)] for MODEL=name lines of an environment file."""
    found = []
    for number, raw in enumerate(source.split("\n"), 1):
        if raw.lstrip().startswith("#"):
            continue
        match = ENV_LINE.match(raw)
        if not match:
            continue
        value = match[2]
        if value and value[0] in "\"'":  # a quoted value ends at its closing quote; the rest is a comment
            end = value.find(value[0], 1)
            value = value[1:end] if end > 0 else value[1:]
        else:
            value = re.split(r"\s+#", value)[0].strip()
        result = _result(match[1], value)
        if result:
            found.append((number, result[0], result[1], "env.key" + (".reference" if result[2] else "")))
    return found


def _line_of(lines: list, key: str, value: str) -> int:
    quoted = f'"{value}"'
    for number, line in enumerate(lines, 1):
        if quoted in line and key in line:
            return number
    for number, line in enumerate(lines, 1):
        if quoted in line or f"'{value}'" in line:
            return number
    return 1


def _walk(node, key=""):
    """(key, string value) for every string under a key, lists included, at any depth."""
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, str):
                yield str(k), v
            elif isinstance(v, (dict, list)):
                yield from _walk(v, str(k))
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, str):
                yield key, item
            elif isinstance(item, (dict, list)):
                yield from _walk(item, key)


def _scan_tree(document, source: str, rule: str, mention: bool = False):
    lines = source.split("\n")
    found, seen = [], set()
    for key, value in _walk(document):
        result = _result(key, value)
        if result and (key, value) not in seen:
            seen.add((key, value))
            found.append((_line_of(lines, key, value), result[0], result[1],
                          rule + (".reference" if result[2] or mention else "")))
    return sorted(found)


def scan_toml(source: str):
    try:
        document = tomllib.loads(source)
    except tomllib.TOMLDecodeError:
        raise ValueError("not valid TOML") from None
    return _scan_tree(document, source, "toml.key")


def scan_json(source: str, settings: bool = True):
    try:
        document = json.loads(source)
    except (json.JSONDecodeError, RecursionError):
        raise ValueError("not valid JSON") from None
    return _scan_tree(document, source, "json.key", mention=not settings)


DOCKER_SETTING = re.compile(r"^(?:ENV|ARG)\s+([A-Za-z_][A-Za-z0-9_]*)(?:=|\s+)(.*)$", re.IGNORECASE)


def dockerfile_as_shell(source: str) -> str:
    """The same text with ENV/ARG lines written as KEY=value and RUN lines as plain commands, so that the
    shell reader handles them. Line numbers are kept; a continued line stays a continued line."""
    lines, continued = [], False
    for raw in source.split("\n"):
        line = raw.strip()
        if continued:
            lines.append(raw)
        elif line.upper().startswith("RUN "):
            lines.append(line[4:])
        elif DOCKER_SETTING.match(line):
            key, value = DOCKER_SETTING.match(line).groups()
            lines.append(f"{key}={value.strip()}")
        else:
            lines.append("")
        continued = (continued or line.upper().startswith("RUN ")) and raw.rstrip().endswith("\\")
    return "\n".join(lines)


def scan_dockerfile(source: str, filename: str):
    return [(line, provider, model, rule.replace("shell.", "docker."))
            for line, provider, model, rule in scan_shell(dockerfile_as_shell(source), filename)]
