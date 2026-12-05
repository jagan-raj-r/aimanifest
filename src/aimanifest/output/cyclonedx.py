"""Minimal CycloneDX 1.6 JSON. Licenses and hashes come in later milestones."""
import json

from .. import __version__
from ..core.model import Evidence, Finding, ScanResult


def _occurrence(e: Evidence) -> dict:
    notes = []
    if e.cell is not None:
        notes.append(f"line {e.line} of cell")
    if e.defined:
        notes.append(f"name set at {e.defined}")
    entry = {"location": e.file if e.cell is None else f"{e.file}#cell{e.cell}"}
    if e.cell is None:
        entry["line"] = e.line
    if notes:
        entry["additionalContext"] = "; ".join(notes)
    return entry


def _risk(finding: Finding) -> str:
    e = finding.evidence
    return json.dumps({"rule": finding.rule, "severity": finding.severity, "file": e.file,
                       "cell": e.cell, "line": e.line or None, "model": finding.model,
                       "modelChosenAtRunTime": finding.runtime, "note": finding.note})


def render(result: ScanResult) -> str:
    components = []
    for component in result.components:
        group, _, name = component.id.rpartition("/")
        entry = {"type": "machine-learning-model",
                 "bom-ref": f"model:{component.provider}:{component.id.lower()}", "name": name}
        if group:
            entry["group"] = group
        entry["properties"] = [{"name": "aimanifest:provider", "value": component.provider}]
        entry["evidence"] = {"occurrences": [_occurrence(e) for e in component.evidence]}
        components.append(entry)
    for weight in result.weight_files:
        components.append({
            "type": "file", "bom-ref": f"weights:{weight.file}", "name": weight.file,
            "properties": [{"name": "aimanifest:kind", "value": "model-weights"},
                           {"name": "aimanifest:size", "value": str(weight.size)}]})
    document = {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {"tools": {"components": [{"type": "application", "name": "aimanifest", "version": __version__}]}},
        "components": components,
    }
    if result.findings:
        # these are usage risks, not known vulnerabilities, so they are not listed as such
        document["properties"] = [{"name": "aimanifest:risk", "value": _risk(f)} for f in result.findings]
    return json.dumps(document, indent=2)
