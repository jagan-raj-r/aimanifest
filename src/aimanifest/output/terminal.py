"""The report for people: boxed tables on a terminal, plain ASCII tables when piped, or the simple list (--plain)."""
from pathlib import PurePosixPath
from ..checks.rules import RULES
from ..core import known
from ..core.model import Component, Evidence, Finding, ScanResult
from . import table

MAX_RISK_ROWS = 30
SHOWN_AS = {"hf-style": "huggingface"}  # the stored value stays as it is in CycloneDX; the screen says it plainly
USE_SHOWN_AS = {"mention": "referenced"}  # likewise: CycloneDX keeps "mention"


def clean(text: str) -> str:
    """Strip control characters, so scanned content cannot drive the terminal."""
    return "".join(c if c.isprintable() else "?" for c in text)


def _provider(component: Component) -> str:
    return SHOWN_AS.get(component.provider, component.provider)


def _use(component: Component) -> str:
    return USE_SHOWN_AS.get(component.use, component.use)


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def risk_rows(findings: list[Finding]) -> list[list[Finding]]:
    """Findings that differ only by place share a row. A finding with no model is a row per file."""
    groups = {}
    for f in findings:  # already ordered, most severe first
        key = (f.severity, f.rule, f.model, f.note, f.evidence.file if f.model is None else None)
        groups.setdefault(key, []).append(f)
    return list(groups.values())


def _summary(result: ScanResult) -> str:
    files = _count(result.files_scanned, "file")
    if result.files_total > result.files_scanned:
        files = f"{result.files_scanned} of {result.files_total} files"
    rows = risk_rows(result.findings)  # the same rows the risk table shows, so the two always agree
    risks = _count(len(rows), "risk")
    if len(result.findings) > len(rows):
        risks += f" in {_count(len(result.findings), 'place')}"
    levels = [f"{sum(1 for r in rows if r[0].severity == s)} {s}" for s in ("high", "medium")
              if any(r[0].severity == s for r in rows)]
    text = (f"Scanned {files}. Found {_count(len(result.components), 'model')}, "
            f"{_count(len(result.weight_files), 'weight file')} and {risks}"
            + (f" ({', '.join(levels)})" if levels else "") + ".")
    if result.hidden:
        text += f" ({result.hidden} more below --min-confidence not shown.)"
    return text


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


def _built_from(result: ScanResult, verbose: bool) -> list[str]:
    built = [(c.id, c.info["baseModels"]) for c in result.components if c.info and c.info.get("baseModels")]
    if not built:
        return []
    shown = built if verbose else built[:10]
    out = ["", "BUILT FROM (as declared by the model's author; the original's license may also apply)"]
    out += [f"  {clean(model)}  <-  {clean(', '.join(bases))}" for model, bases in shown]
    if len(built) > len(shown):
        out.append(f"  ... and {len(built) - len(shown)} more (use -v)")
    return out


def _models(result: ScanResult, verbose: bool) -> list[str]:
    online = result.online_note is not None
    rows = []
    for c in result.components:
        extra = [_license(c), ((c.info or {}).get("sha") or "-")[:7]] if online else []
        rows.append([clean(c.id), _provider(c), c.listed or "-", c.confidence, _use(c), *extra])
    titles = ["MODEL", "PROVIDER", "LISTED", "CONFIDENCE", "USE", *(["LICENSE", "VERSION"] if online else [])]
    widths = [max(len(row[i]) for row in [titles, *rows]) for i in range(len(titles))]
    widths[0] = min(56, widths[0])

    def line(cells, last):
        return "  ".join(f"{cell:<{width}}" for cell, width in zip(cells, widths)) + f"  {last}"

    out = ["", f"LISTED: official = named in the provider's own SDK or docs; community = named by models.dev or "
               f"LiteLLM (list of {known.data()['checked']['names']}).",
           "CONFIDENCE: high = used in a model setting, loader or call; medium = used but unfamiliar, or only "
           "mentioned and clearly a model; low = only mentioned and not clearly a model.",
           "USE: used = the code loads or calls it (retirement checks apply); referenced = it only appears, for "
           "example in a table or a list of supported models.",
           "", line(titles, "FOUND IN")]
    for component, row in zip(result.components, rows):
        shown = component.evidence if verbose else component.evidence[:1]
        out.append(line(row, clean(shown[0].where())))
        out += [line([""] * len(titles), clean(e.where())) for e in shown[1:]]
        hidden = len(component.evidence) - len(shown)
        if hidden:
            out[-1] += f"  (+{hidden} more)"
    return out + _built_from(result, verbose)


_OFFLINE_NOTE = ("'huggingface' names are not confirmed and licenses are not checked."
                " Add --online to ask huggingface.co (it receives the model names).")


def _notes(result: ScanResult, verbose: bool) -> list[str]:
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
    if result.suppressed:
        notes.append("Risks left out on purpose: " + ", ".join(f"{n} by {reason}" for reason, n
                                                              in result.suppressed.items()) + ".")
    notes += [f"WARNING: {clean(note)}" for note in result.waiver_notes]
    if result.files_scanned == 0 and not result.weight_files:
        notes.append("WARNING: no file was read, so nothing was checked. Is this the right folder? "
                     "(--strict or --fail-on makes this an error.)")
    if result.unread_languages:
        total = sum(result.unread_languages.values())
        listed = ", ".join(f"{language} {count}" for language, count
                           in sorted(result.unread_languages.items(), key=lambda item: -item[1]))
        most = total > result.files_scanned
        notes.append(("WARNING: most of the code here is in languages this version does not read. " if most else
                      "Note: some code here is in languages this version does not read. ")
                     + f"{_count(total, 'file')} were not scanned ({listed}), so models and risks in them are missing.")
    if result.ignored_folders:
        names = sorted({PurePosixPath(f).name for f in result.ignored_folders})
        notes.append(f"Folders skipped by name ({len(result.ignored_folders)}): {clean(', '.join(names))}.")
    return [""] + notes if notes else []


def _online_lines(result: ScanResult) -> list[str]:
    if result.online_note:
        return [result.online_note,
                "Licenses are what each model's author declared on Hugging Face. This is not legal advice."]
    return [_OFFLINE_NOTE]


def _plain(result: ScanResult, verbose: bool) -> str:
    out = [_summary(result)]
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
    out += _notes(result, verbose)
    if result.list_note:
        out += ["", result.list_note]
    out += ["", *_online_lines(result)]
    return "\n".join(out)


# ---- the table layout ----------------------------------------------------------------------------------------

def _where(evidence: Evidence, short: bool) -> str:
    if not short:
        return clean(evidence.where())
    name = PurePosixPath(evidence.file).name
    return clean(f"{name}:{evidence.line}" if evidence.cell is None else f"{name} (cell {evidence.cell}, line {evidence.line})")


def _found_in(places: list[Evidence], verbose: bool, short: bool) -> str:
    seen = list(dict.fromkeys(_where(e, short) for e in places))
    if verbose or len(seen) == 1:
        return "\n".join(seen)
    return f"{seen[0]} (+{len(seen) - 1} more)"


def _fitted(titles: list[str], build, drops: list[str], width: int, boxes: bool, color: bool):
    """Try the table whole, then with shorter paths, then without the least important columns.

    build(title, short) gives the cell for one row; returns (lines, dropped titles) or (None, []).
    """
    # a model name is cut in two only when nothing else is left to give, and a column is hidden only after
    # the paths are shortened; the least important columns go first
    steps = [(False, ()), (True, ())] + [(True, tuple(drops[:n])) for n in range(1, len(drops) + 1)]
    for name_floor, tight in ((36, False), (20, False), (20, True)):
        for short, dropped in [s for s in steps if name_floor == 20 or "Confidence" not in s[1]]:
            columns = [t for t in titles if t not in dropped]
            floors = {"Model": name_floor, "Found in": (16 if tight else 24) if short else 30, "License": 16,
                      "What to do": 16 if tight else 24}
            lines = table.draw(columns, build(columns, short), width=width, boxes=boxes, color=color,
                               floors=[floors.get(t) for t in columns],
                               last=tuple(i for i, t in enumerate(columns) if t == "Model"))
            if lines:
                return lines, list(dropped)
    return None, []


def _model_table(result: ScanResult, verbose: bool, width: int, boxes: bool, color: bool):
    online = result.online_note is not None
    titles = ["Model", "Provider", "Listed", "Confidence", "Use", *(["License", "Version"] if online else []),
              "Found in"]

    def build(columns, short):
        rows = []
        for c in result.components:
            cells = {"Model": clean(c.id), "Provider": _provider(c), "Listed": c.listed or "-",
                     "Confidence": c.confidence, "Use": _use(c), "License": _license(c),
                     "Version": ((c.info or {}).get("sha") or "-")[:7],
                     "Found in": _found_in(c.evidence, verbose, short)}
            row = [cells[t] for t in columns]
            if c.use == "mention":
                row[0] = (row[0], "dim")
            rows.append(row)
        return rows

    drops = ["Version", "Listed", "Provider", "Confidence"] if online else ["Listed", "Provider", "Confidence"]
    lines, dropped = _fitted(titles, build, drops, width, boxes, color)
    if lines is None:
        return None
    if dropped:
        lines.append(f"  (narrow window: {', '.join(dropped)} not shown; widen it or use --plain)")
    return lines


def _risk_table(findings: list[Finding], verbose: bool, width: int, boxes: bool, color: bool):
    groups = risk_rows(findings)
    shown = groups if verbose else groups[:MAX_RISK_ROWS]
    titles = ["Severity", "Rule", "Model", "What to do", "Found in"]

    def build(columns, short):
        rows = []
        for members in shown:
            first = members[0]
            cells = {"Severity": (first.severity.upper(), "red+bold" if first.severity == "high" else "yellow"),
                     "Rule": first.rule,
                     "Model": clean(first.model) if first.model else ("(run time)" if first.runtime else "-"),
                     "What to do": clean(first.note) if first.note else RULES[first.rule][1],
                     "Found in": _found_in([f.evidence for f in members], verbose, short)}
            rows.append([cells[t] for t in columns])
        return rows

    lines, _ = _fitted(titles, build, [], width, boxes, color)
    if lines is not None and len(shown) < len(groups):
        lines.append(f"  ... and {len(groups) - len(shown)} more (use -v)")
    return lines


def _key(result: ScanResult) -> list[str]:
    out = ["", "KEY",
           "  Listed      official = named in the provider's own SDK or docs; community = named by models.dev or "
           f"LiteLLM (list of {known.data()['checked']['names']}).",
           "  Confidence  high = used in a model setting, loader or call; medium = used but unfamiliar, or only "
           "mentioned and clearly a model; low = only mentioned and not clearly a model.",
           "  Use         used = the code loads or calls it (retirement checks apply); referenced = it only appears, "
           "for example in a table or a list of supported models."]
    for rule in dict.fromkeys(f.rule for f in result.findings):
        out.append(f"  {rule}: {RULES[rule][0]}.")
    return out


def render(result: ScanResult, verbose: bool = False, *, plain: bool = False, width: int = 120,
           boxes: bool = False, color: bool = False) -> str:
    """The report. `plain` is the simple list layout; otherwise tables are drawn to fit `width`."""
    if plain:
        return _plain(result, verbose)
    out = [table.paint(_summary(result), "bold", color)]
    if result.components:
        lines = _model_table(result, verbose, width, boxes, color)
        out += ["", table.paint("MODELS", "bold", color)] + (lines if lines else _models(result, verbose)[1:])
        out += _built_from(result, verbose)
    if result.weight_files:
        shown = result.weight_files if verbose else result.weight_files[:10]
        out += ["", table.paint("WEIGHT FILES (listed, not opened)", "bold", color)]
        out += [f"  {clean(w.file)}  ({_size(w.size)})" for w in shown]
        if len(result.weight_files) > len(shown):
            out.append(f"  ... and {len(result.weight_files) - len(shown)} more (use -v)")
    if result.findings:
        lines = _risk_table(result.findings, verbose, width, boxes, color)
        out += ["", table.paint("RISKS", "bold", color)] + (lines if lines else _risks(result.findings, verbose)[2:])
    out += _notes(result, verbose)
    if verbose and (result.components or result.findings):
        out += _key(result)
    elif result.components or result.findings:
        out += ["", "Use -v for every location and a key to the columns and rules."]
    if result.list_note:
        out += ["", result.list_note]
    out += ["", *_online_lines(result)]
    return "\n".join(out)
