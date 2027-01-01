"""Runs the detectors over a folder and merges duplicates."""
import datetime
from pathlib import Path

from ..checks import hosted
from ..checks.rules import PICKLE_SUFFIXES, order
from ..detectors import config, javascript, python, text
from . import confidence, known
from .files import (JS_SUFFIXES, SOURCE_SUFFIXES, find_files, is_dockerfile, is_env_file, is_settings_file, is_weight_file,
                    read_text, readable)
from .model import Component, Evidence, Finding, ScanResult, WeightFile
from .notebook import read_notebook

# the sentence-transformers library accepts its own models without the organisation
SHORT_NAME_ORG = "sentence-transformers/"
# parsed trees take about 20 times the size of the source; keep them only up to this much source
KEEP_TREES_BYTES = 20 * 1024 * 1024
# problems a file can cause that are expected; anything else is recorded as an internal error
EXPECTED_ERRORS = (OSError, SyntaxError, ValueError, RecursionError, MemoryError)


class ScanError(Exception):
    """A problem with what the user asked for, to be shown without a traceback."""


def _merge_unknown(components: dict):
    """Fold an unfamiliar name into the same name where another line showed who serves it."""
    served = {}
    for key, component in components.items():
        if key[0] != "unknown":
            served.setdefault(key[1], component)
    for key in [k for k in components if k[0] == "unknown"]:
        target = served.get(key[1])
        if target:
            seen = {(e.file, e.cell, e.line) for e in target.evidence}
            target.evidence += [e for e in components.pop(key).evidence if (e.file, e.cell, e.line) not in seen]


def _merge_short_names(components: dict):
    for key, full in list(components.items()):
        provider, model_id = key
        if provider == "hf-style" and model_id.startswith(SHORT_NAME_ORG):
            short = components.pop((provider, model_id.removeprefix(SHORT_NAME_ORG)), None)
            if short:
                full.evidence += short.evidence


def scan(root: Path, include_tests: bool = False, today: datetime.date | None = None) -> ScanResult:
    components: dict[tuple, Component] = {}
    weights, unresolved, skipped, ignored, unread_languages = [], [], [], [], {}
    sources, parsed, trees, kept = [], set(), {}, 0
    findings = []
    modules = python.Modules()
    unread = set()  # names of files that could not be read

    def add(provider, model_id, evidence):
        key = (provider, model_id.lower())
        components.setdefault(key, Component(model_id, provider)).evidence.append(evidence)

    def failed(name, error):
        """Record that a file could not be read. One bad file must never stop the scan."""
        if type(error) is ValueError:
            reason = str(error)  # our own message, e.g. "file larger than 5 MB"
        elif isinstance(error, MemoryError):
            reason = "too complex to parse"
        elif isinstance(error, RecursionError):
            reason = "nested too deeply"
        elif isinstance(error, EXPECTED_ERRORS):
            reason = type(error).__name__
        else:
            reason = f"internal error ({type(error).__name__}); please report this"
        skipped.append(f"{name}: {reason}")
        unread.add(name)

    def risk(name, issue, cell=None):
        line, rule, severity, model, runtime = issue
        findings.append(Finding(rule, severity, Evidence(name, line, rule, cell), model, runtime))

    if (root.is_file() and root.suffix.lower() not in SOURCE_SUFFIXES and not is_weight_file(root)
            and not is_settings_file(root)):
        raise ScanError(f"unsupported file type {root.suffix or root.name!r}; "
                        f"it reads {', '.join(sorted(SOURCE_SUFFIXES))} files and folders")

    # first pass: parse Python so that constants can be followed across files
    for path, relative in find_files(root, include_tests, lambda name, reason: skipped.append(f"{name}: {reason}"), ignored,
                                         unread_languages):
        name = readable(relative.as_posix())
        if is_weight_file(path):
            try:
                weights.append(WeightFile(name, path.stat().st_size))
            except OSError as error:
                failed(name, error)
                continue
            if path.suffix.lower() in PICKLE_SUFFIXES:
                findings.append(Finding("pickle-weights", "medium", Evidence(name, 0, "pickle-weights")))
            continue
        sources.append((path, name))
        if path.suffix.lower() == ".py":
            try:
                source = read_text(path)
                tree = python.parse(source)
                modules.add(name, tree)
                parsed.add(name)
                if kept + len(source) <= KEEP_TREES_BYTES:  # beyond this the tree is parsed again later
                    trees[name] = tree
                    kept += len(source)
            except Exception as error:  # hostile input can raise anything
                failed(name, error)

    # second pass: find models
    for path, name in sources:
        suffix = path.suffix.lower()
        try:
            if suffix == ".py":
                if name not in parsed:
                    continue
                hits, runtime, issues = python.scan_tree(trees.get(name) or python.parse(read_text(path)), modules, name)
                for issue in issues:
                    risk(name, issue)
                for h in hits:
                    add(h.provider, h.id, Evidence(name, h.line, h.rule, defined=h.defined))
                unresolved += [Evidence(name, line, "python.runtime-name") for line in runtime]
            elif suffix == ".ipynb":
                hits, runtime, broken, issues = python.scan_notebook(read_notebook(path), modules, name)
                for cell, issue in issues:
                    risk(name, issue, cell)
                for cell, h in hits:
                    add(h.provider, h.id, Evidence(name, h.line, h.rule, cell, h.defined))
                unresolved += [Evidence(name, line, "python.runtime-name", cell) for cell, line in runtime]
                if broken:
                    skipped.append(f"{name}: {broken} cell(s) could not be parsed")
            elif is_settings_file(path) and suffix not in (".yaml", ".yml", ".sh"):
                source = read_text(path)
                if is_env_file(path.name):
                    found = config.scan_env(source)
                elif is_dockerfile(path.name):
                    found = config.scan_dockerfile(source, path.name)
                    for line, model in text.unpinned_downloads(config.dockerfile_as_shell(source)):
                        risk(name, (line, "unpinned-model", "medium", model, False))
                    for line in text.remote_code_lines(config.dockerfile_as_shell(source), "shell"):
                        risk(name, (line, "remote-code", "high", None, False))
                    for line, _ in text.unverified_downloads(config.dockerfile_as_shell(source), path.name):
                        risk(name, (line, "unverified-download", "medium", None, False))
                elif suffix == ".toml":
                    found = config.scan_toml(source)
                else:
                    found = config.scan_json(source, config.is_settings_path(name))
                for line, provider, model_id, rule in found:
                    add(provider, model_id, Evidence(name, line, rule))
            elif suffix in JS_SUFFIXES:
                for line, provider, model_id, rule in javascript.scan_javascript(read_text(path)):
                    add(provider, model_id, Evidence(name, line, rule))
            elif suffix in (".yaml", ".yml", ".sh"):
                source = read_text(path)
                found = text.scan_shell(source, path.name) if suffix == ".sh" else text.scan_yaml(source)
                for line, provider, model_id, rule in found:
                    add(provider, model_id, Evidence(name, line, rule))
                for line in text.remote_code_lines(source, "shell" if suffix == ".sh" else "yaml"):
                    risk(name, (line, "remote-code", "high", None, False))
                if suffix == ".sh":
                    for line, model in text.unpinned_downloads(source):
                        risk(name, (line, "unpinned-model", "medium", model, False))
                    for line, _ in text.unverified_downloads(source, path.name):
                        risk(name, (line, "unverified-download", "medium", None, False))
        except Exception as error:  # hostile input can raise anything
            failed(name, error)

    # a router label that looks like a real model name (e.g. gpt-4o) is still reported
    for alias in modules.aliases:
        components.pop(("unknown", alias), None)
    _merge_unknown(components)
    _merge_short_names(components)
    ordered = sorted(components.values(), key=lambda c: (c.id.lower(), c.provider))
    for component in ordered:
        component.evidence.sort(key=lambda e: (e.file, e.cell or 0, e.line))
        component.listed = known.level(component.id)
    confidence.apply(ordered)
    today = today or datetime.date.today()
    findings += hosted.check(ordered, today)
    findings.sort(key=order)
    count = sum(1 for _, name in sources if name not in unread)  # files that were read
    return ScanResult(ordered, weights, unresolved, skipped, count, findings,
                      hosted.list_note(ordered, today), ignored_folders=ignored, files_total=len(sources),
                      unread_languages=unread_languages)
