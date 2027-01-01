"""Compares two CycloneDX files written by this tool: which models and risks are new, which are gone."""
import json
from pathlib import Path


class DiffError(Exception):
    """A file that is not an AI Manifest CycloneDX report; shown without a traceback."""


def _read(path: Path) -> dict:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise DiffError(f"cannot read {path}: {type(error).__name__}") from None
    if not isinstance(document, dict) or document.get("bomFormat") != "CycloneDX":
        raise DiffError(f"{path} is not a CycloneDX file")
    return document


def _risks(entry: dict):
    for prop in entry.get("properties", []):
        if prop.get("name") == "aimanifest:risk":
            try:
                risk = json.loads(prop["value"])
            except (ValueError, KeyError, TypeError):
                continue
            yield risk


def load(path: Path) -> tuple[dict, dict]:
    """({model id: provider}, {(rule, file, model): severity}) of one report."""
    document = _read(path)
    models, risks = {}, {}
    for component in document.get("components", []):
        if component.get("type") == "machine-learning-model":
            name = "/".join(x for x in (component.get("group"), component.get("name")) if x)
            provider = next((p["value"] for p in component.get("properties", [])
                             if p.get("name") == "aimanifest:provider"), "")
            models[name] = provider
        for risk in _risks(component):
            risks[(risk.get("rule", ""), risk.get("file", ""), risk.get("model", ""))] = risk.get("severity", "")
    for risk in _risks(document):
        risks[(risk.get("rule", ""), risk.get("file", ""), risk.get("model", ""))] = risk.get("severity", "")
    return models, risks


def compare(old: Path, new: Path) -> tuple[str, int]:
    """(the report text, the number of new risks)."""
    old_models, old_risks = load(old)
    new_models, new_risks = load(new)
    added = sorted(set(new_models) - set(old_models))
    removed = sorted(set(old_models) - set(new_models))
    fresh = sorted(set(new_risks) - set(old_risks))
    fixed = sorted(set(old_risks) - set(new_risks))
    out = [f"Models: {len(added)} new, {len(removed)} gone ({len(new_models)} now).",
           f"Risks:  {len(fresh)} new, {len(fixed)} gone ({len(new_risks)} now)."]
    out += [f"  + model {name} ({new_models[name]})" for name in added]
    out += [f"  - model {name}" for name in removed]
    out += [f"  + {new_risks[k].upper() or '?'} {k[0]}" + (f" {k[2]}" if k[2] else "") + f"  {k[1]}" for k in fresh]
    out += [f"  - {k[0]}" + (f" {k[2]}" if k[2] else "") + f"  {k[1]}" for k in fixed]
    return "\n".join(out), len(fresh)
