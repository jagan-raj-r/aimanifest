"""Plain text report."""
from ..core.model import ScanResult


def clean(text: str) -> str:
    """Strip control characters, so scanned content cannot drive the terminal."""
    return "".join(c if c.isprintable() else "?" for c in text)


def _size(count: int) -> str:
    for unit in ("B", "KB", "MB"):
        if count < 1024:
            return f"{count:.0f} {unit}"
        count /= 1024
    return f"{count:.1f} GB"


def render(result: ScanResult, verbose: bool = False) -> str:
    out = [f"Scanned {result.files_scanned} files. Found {len(result.components)} model(s)"
           f" and {len(result.weight_files)} weight file(s)."]
    if result.components:
        width = min(56, max(len(c.id) for c in result.components))
        pad = max(len("PROVIDER"), max(len(c.provider) for c in result.components))
        out += ["", f"{'MODEL':<{width}}  {'PROVIDER':<{pad}}  FOUND IN"]
        for component in result.components:
            shown = component.evidence if verbose else component.evidence[:1]
            out.append(f"{clean(component.id):<{width}}  {component.provider:<{pad}}  {clean(shown[0].where())}")
            out += [f"{'':<{width}}  {'':<{pad}}  {clean(e.where())}" for e in shown[1:]]
            hidden = len(component.evidence) - len(shown)
            if hidden:
                out[-1] += f"  (+{hidden} more)"
    if result.weight_files:
        shown = result.weight_files if verbose else result.weight_files[:10]
        out += ["", "WEIGHT FILES (listed, not opened)"]
        out += [f"  {clean(w.file)}  ({_size(w.size)})" for w in shown]
        if len(result.weight_files) > len(shown):
            out.append(f"  ... and {len(result.weight_files) - len(shown)} more (use -v)")
    notes = []
    if result.unresolved:
        notes.append(f"{len(result.unresolved)} model load(s) use a name that can be decided at runtime.")
        if verbose:
            notes += [f"  {clean(e.where())}" for e in result.unresolved]
    if result.skipped:
        notes.append(f"WARNING: {len(result.skipped)} file(s) could not be fully read; models in them may be missing.")
        shown = result.skipped if verbose else result.skipped[:10]
        notes += [f"  {clean(s)}" for s in shown]
        if len(result.skipped) > len(shown):
            notes.append(f"  ... and {len(result.skipped) - len(shown)} more (use -v)")
    if notes:
        out += [""] + notes
    out += ["", "'hf-style' names are not yet confirmed against a registry. Licenses and risk checks are not included yet."]
    return "\n".join(out)
