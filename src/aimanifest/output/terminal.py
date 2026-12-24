"""Plain text report."""
from pathlib import PurePosixPath
from ..checks.rules import RULES
from ..core import known
from ..core.model import Component, Finding, ScanResult


def clean(text: str) -> str:
    """Strip control characters, so scanned content cannot drive the terminal."""
    return "".join(c if c.isprintable() else "?" for c in text)


def _size(count: int) -> str:
    for unit in ("B", "KB", "MB"):
        if count < 1024:
            return f"{count:.0f} {unit}"
        count /= 1024
    return f"{count:.1f} GB"


def _place(finding: Finding) -> str:
    e = finding.evidence
    place = e.where() if e.line else e.file  # weight files have no line
    if finding.model:
        detail = f": {finding.note}" if finding.note else ""
        return f"{place}  {finding.model}{detail}"
    return f"{place}  (model chosen at run time)" if finding.runtime else place


def _risks(findings: list[Finding], verbose: bool) -> list[str]:
    groups = {}
    for finding in findings:  # already ordered, most severe first
        groups.setdefault((finding.severity, finding.rule), []).append(finding)
    out = ["", "RISKS"]
    for (severity, rule), members in groups.items():
        explanation, fix = RULES[rule]
        out += [f"  {severity.upper()}  {rule} ({len(members)}): {explanation}.", f"    Fix: {fix}."]
        shown = members if verbose else members[:5]
        out += [f"      {clean(_place(f))}" for f in shown]
        if len(members) > len(shown):
            out.append(f"      ... and {len(members) - len(shown)} more (use -v)")
    return out


def _license(component: Component) -> str:
    info = component.info
    if info is None:
        return "-"  # not a Hugging Face name
    if info["status"] != "found":
        return "not found" if info["status"] == "not-found" else "not checked"
    text = clean(info.get("license") or "not declared")[:80]  # long enough for any real name
    if info.get("custom"):
        text += " (custom)"
    return f"{text} (gated)" if info.get("gated") else text


def _models(result: ScanResult, verbose: bool) -> list[str]:
    online = result.online_note is not None
    rows = []
    for c in result.components:
        extra = [_license(c), ((c.info or {}).get("sha") or "-")[:7]] if online else []
        rows.append([clean(c.id), c.provider, c.listed or "-", c.confidence, c.use, *extra])
    titles = ["MODEL", "PROVIDER", "LISTED", "CONFIDENCE", "USE", *(["LICENSE", "VERSION"] if online else [])]
    widths = [max(len(row[i]) for row in [titles, *rows]) for i in range(len(titles))]
    widths[0] = min(56, widths[0])

    def line(cells, last):
        return "  ".join(f"{cell:<{width}}" for cell, width in zip(cells, widths)) + f"  {last}"

    out = ["", f"LISTED: official = named in the provider's own SDK or docs; community = named by models.dev or "
               f"LiteLLM (list of {known.data()['checked']['names']}).",
           "CONFIDENCE: high = used in a model setting, loader or call; medium = used but unfamiliar, or only "
           "mentioned and clearly a model; low = only mentioned and not clearly a model.",
           "USE: used = the code loads or calls it (retirement checks apply); mention = it only appears, for "
           "example in a table or a list of supported models.",
           "", line(titles, "FOUND IN")]
    for component, row in zip(result.components, rows):
        shown = component.evidence if verbose else component.evidence[:1]
        out.append(line(row, clean(shown[0].where())))
        out += [line([""] * len(titles), clean(e.where())) for e in shown[1:]]
        hidden = len(component.evidence) - len(shown)
        if hidden:
            out[-1] += f"  (+{hidden} more)"
    built = [(c.id, c.info["baseModels"]) for c in result.components if c.info and c.info.get("baseModels")]
    if built:
        shown = built if verbose else built[:10]
        out += ["", "BUILT FROM (as declared by the model's author; the original's license may also apply)"]
        out += [f"  {clean(model)}  <-  {clean(', '.join(bases))}" for model, bases in shown]
        if len(built) > len(shown):
            out.append(f"  ... and {len(built) - len(shown)} more (use -v)")
    return out


def render(result: ScanResult, verbose: bool = False) -> str:
    out = [f"Scanned {result.files_scanned} files. Found {len(result.components)} model(s),"
           f" {len(result.weight_files)} weight file(s) and {len(result.findings)} risk(s)."]
    if result.hidden:
        out[0] += f" ({result.hidden} more below --min-confidence not shown.)"
    if result.components:
        out += _models(result, verbose)
    if result.weight_files:
        shown = result.weight_files if verbose else result.weight_files[:10]
        out += ["", "WEIGHT FILES (listed, not opened)"]
        out += [f"  {clean(w.file)}  ({_size(w.size)})" for w in shown]
        if len(result.weight_files) > len(shown):
            out.append(f"  ... and {len(result.weight_files) - len(shown)} more (use -v)")
    if result.findings:
        out += _risks(result.findings, verbose)
    notes = []
    if result.unresolved:
        hint = "" if verbose else " Use -v to list them."
        notes.append(f"{len(result.unresolved)} place(s) load a model whose name can be set at run time"
                     " (for example, by a command-line argument).")
        notes.append(f"Models chosen that way may be missing from the list.{hint}")
        if verbose:
            notes += [f"  {clean(e.where())}" for e in result.unresolved]
    if result.skipped:
        notes.append(f"WARNING: {len(result.skipped)} file(s) or folder(s) were not fully read; "
                     "models and risks in them may be missing (use --strict to fail on this).")
        shown = result.skipped if verbose else result.skipped[:10]
        notes += [f"  {clean(s)}" for s in shown]
        if len(result.skipped) > len(shown):
            notes.append(f"  ... and {len(result.skipped) - len(shown)} more (use -v)")
    if result.ignored_folders:
        names = sorted({PurePosixPath(f).name for f in result.ignored_folders})
        notes.append(f"Folders skipped by name ({len(result.ignored_folders)}): {clean(', '.join(names))}.")
    if notes:
        out += [""] + notes
    if result.list_note:
        out += ["", result.list_note]
    if result.online_note:
        out += ["", result.online_note,
                "Licenses are what each model's author declared on Hugging Face. This is not legal advice."]
    else:
        out += ["", "'hf-style' names are not confirmed and licenses are not checked."
                    " Add --online to ask huggingface.co (it receives the model names)."]
    return "\n".join(out)
