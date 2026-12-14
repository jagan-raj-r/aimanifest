"""How sure the tool is that a reported name is a model, and whether the code uses it or only mentions it.

used     the code loads, calls or configures it: a model setting, a loader, a call
mention  the name only appears: a table, a list of supported models, a router, a prefix check

confidence
  high    used, and the place or the name's shape says it is a model
  medium  used but the name is unfamiliar, or only mentioned and clearly a hosted or listed model
  low     only mentioned, and neither a provider's own naming nor on a known-model list
"""
from dataclasses import replace

from .model import Component, ScanResult

LEVELS = ("low", "medium", "high")
UNSURE_PROVIDERS = {"unknown", "download"}  # no provider's naming and no registry to confirm them
NOT_PROVIDER_NAMING = {"hf-style", "api-catalog", "unknown", "download"}


def assess(component: Component) -> tuple[str, str]:
    """Return (confidence, use)."""
    used = any(not e.rule.endswith(".reference") for e in component.evidence)
    if used:
        return ("medium" if component.provider in UNSURE_PROVIDERS else "high"), "used"
    clear = component.provider not in NOT_PROVIDER_NAMING or component.listed is not None
    return ("medium" if clear else "low"), "mention"


def apply(components: list[Component]):
    for component in components:
        component.confidence, component.use = assess(component)


def at_least(result: ScanResult, minimum: str) -> ScanResult:
    """The result without models below `minimum`. Risks are kept: they come from how a name is used."""
    wanted = LEVELS.index(minimum)
    kept = [c for c in result.components if LEVELS.index(c.confidence) >= wanted]
    return replace(result, components=kept, hidden=len(result.components) - len(kept))
