"""Minimal CycloneDX 1.6 JSON. Licenses, hashes and findings come in later milestones."""
import json

from .. import __version__
from ..core.model import ScanResult


def render(result: ScanResult) -> str:
    components = []
    for component in result.components:
        group, _, name = component.id.rpartition("/")
        entry = {"type": "machine-learning-model", "bom-ref": f"model:{component.id.lower()}", "name": name}
        if group:
            entry["group"] = group
        entry["evidence"] = {"occurrences": [
            {"location": e.file if e.cell is None else f"{e.file}#cell{e.cell}",
             **({"line": e.line} if e.cell is None else {"additionalContext": f"line {e.line} of cell"})}
            for e in component.evidence]}
        components.append(entry)
    return json.dumps({
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {"tools": {"components": [{"type": "application", "name": "aimanifest", "version": __version__}]}},
        "components": components,
    }, indent=2)
