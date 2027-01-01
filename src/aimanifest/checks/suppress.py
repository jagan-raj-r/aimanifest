"""Risks a team has decided to live with: an inline comment, a baseline of today's risks, or a waiver file.

Nothing is hidden silently: every suppressed risk is counted in the report, and a waiver that has expired stops
applying and is named.
"""
import datetime
import fnmatch
import json
import re
import tomllib
from dataclasses import replace
from pathlib import Path

from ..core.model import ScanResult

INLINE = re.compile(r"aimanifest:\s*ignore(?:\[([\w,\s-]+)\])?")
WAIVER_FILE = ".aimanifest.toml"


class SuppressError(Exception):
    """A baseline or waiver file that cannot be used; shown without a traceback."""


def _key(finding) -> tuple:
    return finding.rule, finding.evidence.file, (finding.model or "").lower()


def baseline_entries(findings) -> list[dict]:
    """The risks of a scan as a baseline: rule, file and model, but no line, because lines move."""
    entries = {_key(f): {"rule": f.rule, "file": f.evidence.file, **({"model": f.model} if f.model else {})}
               for f in findings}
    return [entries[k] for k in sorted(entries)]


def write_baseline(path: Path, findings):
    path.write_text(json.dumps({"aimanifest-baseline": 1, "risks": baseline_entries(findings)}, indent=2) + "\n",
                    encoding="utf-8")


def read_baseline(path: Path) -> set:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        return {(e["rule"], e["file"], (e.get("model") or "").lower()) for e in document["risks"]}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SuppressError(f"cannot read the baseline {path}: {type(error).__name__}") from None


def read_waivers(path: Path, today: datetime.date) -> tuple[list[dict], list[str]]:
    """(active waivers, notes about waivers that no longer apply)."""
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise SuppressError(f"cannot read the waivers {path}: {type(error).__name__}") from None
    active, notes = [], []
    for number, waiver in enumerate(document.get("waiver", []), 1):
        if not isinstance(waiver, dict) or not waiver.get("rule") or not str(waiver.get("reason", "")).strip():
            raise SuppressError(f"{path}: waiver {number} needs a rule and a reason")
        expires = waiver.get("expires")
        if isinstance(expires, datetime.datetime):
            expires = expires.date()
        if expires is not None and not isinstance(expires, datetime.date):
            raise SuppressError(f"{path}: waiver {number} has an expires that is not a date (use 2027-06-30)")
        if expires is not None and expires < today:
            notes.append(f"waiver for {waiver['rule']}"
                         + (f" on {waiver['model']}" if waiver.get("model") else "")
                         + f" expired on {expires}: {waiver['reason']}")
            continue
        active.append(waiver)
    return active, notes


def _waived(finding, waivers) -> bool:
    for w in waivers:
        if w["rule"] != finding.rule:
            continue
        if w.get("model") and w["model"].lower() != (finding.model or "").lower():
            continue
        if w.get("file") and not fnmatch.fnmatch(finding.evidence.file, w["file"]):
            continue
        return True
    return False


def _inline(finding, root: Path, cache: dict) -> bool:
    e = finding.evidence
    if e.cell is not None or not e.line:
        return False
    path = root if root.is_file() else root / e.file
    if e.file not in cache:
        try:
            cache[e.file] = path.read_text(encoding="utf-8", errors="replace").split("\n")
        except OSError:
            cache[e.file] = []
    lines = cache[e.file]
    for number in (e.line, e.line - 1):  # on the line itself, or on the line above it
        if 1 <= number <= len(lines):
            match = INLINE.search(lines[number - 1])
            if match and (not match[1] or finding.rule in {r.strip() for r in match[1].split(",")}):
                return True
    return False


def apply(result: ScanResult, root: Path, *, baseline: set | None = None, waivers_path: Path | None = None,
          today: datetime.date | None = None) -> ScanResult:
    """The result without the risks that are suppressed, counted by reason."""
    today = today or datetime.date.today()
    waivers, notes = read_waivers(waivers_path, today) if waivers_path else ([], [])
    counts, kept, cache = {"inline": 0, "baseline": 0, "waiver": 0}, [], {}
    for finding in result.findings:
        if _inline(finding, root, cache):
            counts["inline"] += 1
        elif baseline is not None and _key(finding) in baseline:
            counts["baseline"] += 1
        elif _waived(finding, waivers):
            counts["waiver"] += 1
        else:
            kept.append(finding)
    counts = {reason: n for reason, n in counts.items() if n}
    return replace(result, findings=kept, suppressed=counts, waiver_notes=notes)
