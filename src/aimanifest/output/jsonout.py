"""A plain JSON report, for scripts: models, risks and what was left out, with no CycloneDX vocabulary to learn."""
import json

from .. import __version__
from ..checks.rules import RULES
from ..core.model import ScanResult


def _place(e) -> dict:
    place = {"file": e.file}
    if e.line:
        place["line"] = e.line
    if e.cell is not None:
        place["cell"] = e.cell
    return place


def render(result: ScanResult) -> str:
    document = {
        "tool": {"name": "aimanifest", "version": __version__},
        "summary": {"files_read": result.files_scanned, "files_found": result.files_total,
                    "models": len(result.components), "weight_files": len(result.weight_files),
                    "risk_places": len(result.findings)},
        "models": [{"id": c.id, "provider": c.provider, "listed": c.listed, "confidence": c.confidence,
                    "use": c.use, "locations": [{**_place(e), "rule": e.rule} for e in c.evidence]}
                   for c in result.components],
        "weight_files": [{"file": w.file, "bytes": w.size} for w in result.weight_files],
        "risks": [{"rule": f.rule, "severity": f.severity, "model": f.model, "note": f.note,
                   "chosen_at_run_time": f.runtime or None, **_place(f.evidence),
                   "explanation": RULES[f.rule][0], "fix": RULES[f.rule][1]} for f in result.findings],
        "model_names_chosen_at_run_time": [{**_place(e)} for e in result.unresolved],
        "not_read": {"files_or_folders_skipped": result.skipped, "folders_ignored_by_name": result.ignored_folders,
                     "files_in_languages_not_read": result.unread_languages},
        "risks_left_out_on_purpose": result.suppressed,
        "expired_waivers": result.waiver_notes,
    }
    for risk in document["risks"]:
        for key in [k for k, v in risk.items() if v is None]:
            del risk[key]
    return json.dumps(document, indent=2)
