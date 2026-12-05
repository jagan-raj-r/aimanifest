"""Runs the detectors over a folder and merges duplicates."""
from pathlib import Path

from ..detectors import huggingface
from .files import find_files, read_text
from .model import Component, Evidence, ScanResult


def scan(root: Path, include_tests: bool = False) -> ScanResult:
    components: dict[str, Component] = {}
    unresolved, skipped, count = [], [], 0

    def add(model_id, evidence):
        component = components.setdefault(model_id.lower(), Component(model_id))
        component.evidence.append(evidence)

    for path, relative in find_files(root, include_tests):
        name = relative.as_posix()
        count += 1
        try:
            source = read_text(path)
            suffix = path.suffix.lower()
            if suffix == ".py":
                found, runtime = huggingface.scan_python(source)
                for line, model_id, rule in found:
                    add(model_id, Evidence(name, line, rule))
                unresolved += [Evidence(name, line, "hf.runtime-name") for line in runtime]
            elif suffix == ".ipynb":
                found, runtime, failed = huggingface.scan_notebook(source)
                for cell, line, model_id, rule in found:
                    add(model_id, Evidence(name, line, rule, cell))
                unresolved += [Evidence(name, line, "hf.runtime-name", cell) for cell, line in runtime]
                if failed:
                    skipped.append(f"{name}: {failed} cell(s) could not be parsed")
            else:
                for line, model_id, rule in huggingface.scan_yaml(source):
                    add(model_id, Evidence(name, line, rule))
        except (OSError, SyntaxError, ValueError, RecursionError, AttributeError) as error:
            skipped.append(f"{name}: {type(error).__name__}")

    ordered = [components[key] for key in sorted(components)]
    for component in ordered:
        component.evidence.sort(key=lambda e: (e.file, e.cell or 0, e.line))
    return ScanResult(ordered, unresolved, skipped, count)
