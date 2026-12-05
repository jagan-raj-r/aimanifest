"""Plain text report."""
from ..core.model import ScanResult


def clean(text: str) -> str:
    """Strip control characters, so scanned content cannot drive the terminal."""
    return "".join(c if c.isprintable() else "?" for c in text)


def render(result: ScanResult, verbose: bool = False) -> str:
    out = [f"Scanned {result.files_scanned} files. Found {len(result.components)} model(s)."]
    if result.components:
        width = min(60, max(len(c.id) for c in result.components))
        out += ["", f"{'MODEL':<{width}}  FOUND IN"]
        for component in result.components:
            shown = component.evidence if verbose else component.evidence[:1]
            out.append(f"{clean(component.id):<{width}}  {clean(shown[0].where())}")
            out += [f"{'':<{width}}  {clean(e.where())}" for e in shown[1:]]
            hidden = len(component.evidence) - len(shown)
            if hidden:
                out[-1] += f"  (+{hidden} more)"
    notes = []
    if result.unresolved:
        notes.append(f"{len(result.unresolved)} model load(s) use a name known only at runtime.")
        if verbose:
            notes += [f"  {clean(e.where())}" for e in result.unresolved]
    if result.skipped:
        notes.append(f"{len(result.skipped)} file(s) could not be fully read.")
        if verbose:
            notes += [f"  {clean(s)}" for s in result.skipped]
    if notes:
        out += [""] + notes
    out += ["", "This version finds Hugging Face style model IDs only."]
    return "\n".join(out)
