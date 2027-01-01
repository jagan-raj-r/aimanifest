"""A Markdown report for people who are not at a terminal: a pull request comment, a wiki page, an audit folder."""
from .. import __version__
from ..checks.rules import RULES
from ..core.model import ScanResult
from .terminal import _provider, _use, clean, risk_rows

# what an AI inventory can help show; the wording is deliberately modest, and a person decides what counts as evidence
CONTROLS = (
    ("EU AI Act", "Article 11 and Annex IV, point 2(a): technical documentation, including pre-trained systems or "
                  "tools from third parties and how they are used",
     "The list of models the code uses, with where each is used"),
    ("NIST AI RMF 1.0", "GOVERN 6.1 and MAP 4.1: risks of third-party software and data, and of the components of an "
                        "AI system",
     "The model inventory and the supply-chain risks found (remote code, unpinned or unverified downloads, pickle)"),
    ("SOC 2 (2017 criteria)", "CC9.2 vendor and business-partner risk; CC7.1 detection of new vulnerabilities",
     "Hosted models with retirement dates, and risks found at scan time"),
    ("ISO/IEC 42001", "Annex A, third-party and customer relationships",
     "The providers the code depends on"),
)


def _cell(text) -> str:
    return clean(str(text)).replace("|", "\\|").replace("\n", " ")


def render(result: ScanResult, title: str = "AI Manifest report") -> str:
    out = [f"# {_cell(title)}", "",
           f"Made by aimanifest {__version__}. Model data checked: names {_checked('names')}, "
           f"retirements {_checked('retirements')}.", "", "## Summary", "",
           f"- Files read: {result.files_scanned}" + (f" of {result.files_total}" if result.files_total > result.files_scanned else ""),
           f"- Models found: {len(result.components)}",
           f"- Weight files: {len(result.weight_files)}"]
    rows = risk_rows(result.findings)
    out.append(f"- Risks: {len(rows)} ({sum(1 for r in rows if r[0].severity == 'high')} high, "
               f"{sum(1 for r in rows if r[0].severity == 'medium')} medium) in {len(result.findings)} places")
    if result.suppressed:
        out.append("- Left out on purpose: " + ", ".join(f"{n} by {why}" for why, n in result.suppressed.items()))
    out += ["", "## Models", ""]
    if result.components:
        out += ["| Model | Provider | Listed | Confidence | Use | Found in |", "|---|---|---|---|---|---|"]
        for c in result.components:
            where = c.evidence[0].where() + (f" (+{len(c.evidence) - 1} more)" if len(c.evidence) > 1 else "")
            out.append(f"| {_cell(c.id)} | {_provider(c)} | {c.listed or '-'} | {c.confidence} | {_use(c)} | {_cell(where)} |")
    else:
        out.append("No models found.")
    out += ["", "## Risks", ""]
    if rows:
        out += ["| Severity | Rule | Model | What to do | Found in |", "|---|---|---|---|---|"]
        for members in rows:
            first = members[0]
            where = first.evidence.where() + (f" (+{len(members) - 1} more)" if len(members) > 1 else "")
            out.append(f"| {first.severity.upper()} | {first.rule} | {_cell(first.model or ('(run time)' if first.runtime else '-'))} "
                       f"| {_cell(first.note or RULES[first.rule][1])} | {_cell(where)} |")
        out += ["", "What the rules mean:", ""]
        out += [f"- `{rule}`: {RULES[rule][0]}." for rule in dict.fromkeys(f.rule for f in result.findings)]
    else:
        out.append("No risks found.")
    out += ["", "## What was not read", ""]
    gaps = []
    if result.unread_languages:
        gaps.append("Code in languages this version does not read: " + ", ".join(
            f"{lang} ({n} files)" for lang, n in result.unread_languages.items()) + ".")
    if result.skipped:
        gaps.append(f"{len(result.skipped)} file(s) or folder(s) could not be fully read, for example: "
                    + _cell("; ".join(result.skipped[:3])) + ".")
    if result.unresolved:
        gaps.append(f"{len(result.unresolved)} place(s) load a model whose name is set at run time and is not listed.")
    gaps += [f"Expired waiver: {_cell(note)}" for note in result.waiver_notes]
    out += [f"- {g}" for g in gaps] or ["Nothing was left out that the tool knows of."]
    out += ["", "## Where this can help as evidence", "",
            "An inventory found by reading code. It does not prove what runs in production, and it is not a "
            "compliance determination; agree with your auditor what counts as evidence.", "",
            "| Framework | Reference | What this report contributes |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in CONTROLS]
    return "\n".join(out) + "\n"


def _checked(field: str) -> str:
    from ..core import known
    return known.data()["checked"][field]
