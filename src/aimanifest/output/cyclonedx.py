"""CycloneDX 1.6 JSON.

Risks are written twice, so that both simple and standard tooling can use them: as `aimanifest:risk` properties on
the component they affect (or on the document when no model is known), and as entries of `vulnerabilities`, with
the rule as the id, `aimanifest` as the source, a severity, the advice, and the component or project they affect.
They are usage risks, not CVEs: the id is the name of a rule, not a database entry.
"""
import datetime
import json
import uuid
from urllib.parse import quote

from .. import __version__
from pathlib import Path

from ..checks.rules import RULES
from ..core import project
from ..core.model import Component, Evidence, Finding, ScanResult

# Hugging Face license names that are also SPDX identifiers (which differ only in capitals)
SPDX = {name.lower(): name for name in (
    "Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause", "MPL-2.0", "ISC", "Unlicense", "Artistic-2.0",
    "CC0-1.0", "CC-BY-3.0", "CC-BY-4.0", "CC-BY-SA-3.0", "CC-BY-SA-4.0", "CC-BY-NC-3.0", "CC-BY-NC-4.0",
    "CC-BY-NC-SA-3.0", "CC-BY-NC-SA-4.0", "CC-BY-NC-ND-3.0", "CC-BY-NC-ND-4.0", "CC-BY-ND-4.0",
    "AFL-3.0", "ECL-2.0", "EPL-2.0", "PDDL-1.0", "ODbL-1.0")}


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


def _risk(finding: Finding) -> dict:
    e = finding.evidence
    value = {"rule": finding.rule, "severity": finding.severity, "file": e.file,
             "cell": e.cell, "line": e.line or None, "model": finding.model,
             "modelChosenAtRunTime": finding.runtime, "note": finding.note}
    return {"name": "aimanifest:risk", "value": json.dumps({k: v for k, v in value.items() if v is not None and v is not False})}


def _license(name: str) -> dict:
    spdx = SPDX.get(name.lower())
    return {"license": {"id": spdx} if spdx else {"name": name}}


def _add_info(entry: dict, component: Component):
    """Details from the online lookup, when it was run."""
    info = component.info
    if info is None:
        return
    entry["properties"].append({"name": "aimanifest:huggingface", "value": info["status"]})
    if info["status"] != "found":
        return
    if info.get("sha"):
        entry["version"] = info["sha"]  # the current version, not necessarily the one the code gets
    if info.get("license"):
        entry["licenses"] = [_license(info["license"])]
        if info.get("licenseLink"):
            entry["licenses"][0]["license"]["url"] = info["licenseLink"]
    entry["properties"].append({"name": "aimanifest:gated", "value": str(bool(info.get("gated"))).lower()})
    entry["properties"] += [{"name": "aimanifest:base-model", "value": b} for b in info.get("baseModels", [])]
    entry["externalReferences"] = [
        {"type": "distribution", "url": "https://huggingface.co/" + quote(info.get("id") or component.id)}]


def _target(finding: Finding, models: dict, files: dict) -> dict | None:
    """The component a finding is about."""
    if finding.rule == "pickle-weights":
        return files.get(finding.evidence.file)
    if not finding.model:
        return None
    name = finding.model.lower()
    # a short sentence-transformers name is listed under its full name
    return models.get(name) or models.get(f"sentence-transformers/{name}")


PROJECT_REF = "project"


def _purl(component: Component) -> str | None:
    """A package URL for a Hugging Face model (the type the purl specification has for them)."""
    if component.provider != "hf-style" or "/" not in component.id:
        return None
    sha = (component.info or {}).get("sha")
    return "pkg:huggingface/" + quote(component.id, safe="/") + (f"@{sha}" if sha else "")


def _vulnerability(finding: Finding, number: int, affects: str) -> dict:
    e = finding.evidence
    explanation, fix = RULES[finding.rule]
    entry = {"bom-ref": f"risk:{number}", "id": finding.rule, "source": {"name": "aimanifest"},
             "ratings": [{"source": {"name": "aimanifest"}, "severity": finding.severity, "method": "other"}],
             "description": explanation[0].upper() + explanation[1:] + (f": {finding.note}" if finding.note else "") + ".",
             "recommendation": fix[0].upper() + fix[1:] + ".",
             "affects": [{"ref": affects}],
             "properties": [{"name": "aimanifest:file", "value": e.file}]}
    if e.line:
        entry["properties"].append({"name": "aimanifest:line", "value": str(e.line)})
    if e.cell is not None:
        entry["properties"].append({"name": "aimanifest:cell", "value": str(e.cell)})
    if finding.model:
        entry["properties"].append({"name": "aimanifest:model", "value": finding.model})
    return entry


def render(result: ScanResult, root: Path | None = None) -> str:
    components, models, files = [], {}, {}
    for component in result.components:
        group, _, name = component.id.rpartition("/")
        entry = {"type": "machine-learning-model",
                 "bom-ref": f"model:{component.provider}:{component.id.lower()}", "name": name}
        if group:
            entry["group"] = group
        entry["properties"] = [{"name": "aimanifest:provider", "value": component.provider},
                               {"name": "aimanifest:listed", "value": component.listed or "no"},
                               {"name": "aimanifest:confidence", "value": component.confidence},
                               {"name": "aimanifest:use", "value": component.use}]
        entry["evidence"] = {"occurrences": [_occurrence(e) for e in component.evidence]}
        purl = _purl(component)
        if purl:
            entry["purl"] = purl
        _add_info(entry, component)
        components.append(entry)
        # when two providers share a name, Hugging Face risks belong to the hf-style one
        if component.provider == "hf-style" or component.id.lower() not in models:
            models[component.id.lower()] = entry
    for weight in result.weight_files:
        entry = {"type": "file", "bom-ref": f"weights:{weight.file}", "name": weight.file,
                 "properties": [{"name": "aimanifest:kind", "value": "model-weights"},
                                {"name": "aimanifest:size", "value": str(weight.size)}]}
        files[weight.file] = entry
        components.append(entry)
    elsewhere, vulnerabilities = [], []
    for number, finding in enumerate(result.findings, 1):
        target = _target(finding, models, files)
        (target["properties"] if target else elsewhere).append(_risk(finding))
        vulnerabilities.append(_vulnerability(finding, number, target["bom-ref"] if target else PROJECT_REF))
    now = datetime.datetime.now(datetime.timezone.utc)
    document = {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "serialNumber": f"urn:uuid:{uuid.uuid4()}", "version": 1,
        "metadata": {"timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "tools": {"components": [{"type": "application", "name": "aimanifest", "version": __version__}]}},
        "components": components,
    }
    subject = {"type": "application", "bom-ref": PROJECT_REF, "name": project.name(root) if root else "project"}
    commit = project.commit(root) if root else None
    if commit:
        subject["version"] = commit
        subject["properties"] = [{"name": "aimanifest:git-commit", "value": commit}]
    document["metadata"]["component"] = subject
    document["dependencies"] = [{"ref": PROJECT_REF, "dependsOn": [c["bom-ref"] for c in components
                                                                   if c["type"] == "machine-learning-model"]}]
    if vulnerabilities:
        document["vulnerabilities"] = vulnerabilities
    # what was not read matters as much as what was found: a missing model may be in a skipped file
    elsewhere += [{"name": "aimanifest:skipped", "value": reason} for reason in result.skipped]
    elsewhere += [{"name": "aimanifest:ignored-folder", "value": folder} for folder in result.ignored_folders]
    elsewhere += [{"name": "aimanifest:unread-language", "value": f"{language}: {count} files"}
                  for language, count in result.unread_languages.items()]
    elsewhere += [{"name": "aimanifest:suppressed-risks", "value": f"{reason}: {count}"}
                  for reason, count in result.suppressed.items()]
    if elsewhere:
        document["properties"] = elsewhere
    return json.dumps(document, indent=2)
