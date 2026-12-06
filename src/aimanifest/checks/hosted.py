"""Checks for hosted models: retired, deprecated, redirected and floating names.

retirements.json is built from the providers' official pages by tools/update_retirements.py. The dates
apply to the provider's own API. Cloud platforms that resell these models can use other dates.
"""
import datetime
import json
from functools import cache
from importlib import resources

from ..core.model import Component, Finding

SOON_DAYS = 30
STALE_DAYS = 90
FLOATING = ("-latest", ":latest")
NOT_HOSTED = {"hf-style", "unknown", "download"}


@cache
def retirements() -> dict:
    return json.loads(resources.files(__package__).joinpath("retirements.json").read_text(encoding="utf-8"))


def _day(value: str) -> str:
    day = datetime.date.fromisoformat(value)
    return f"{day:%b} {day.day}, {day.year}"


def _replacement(entry: dict, models: dict, today: datetime.date) -> str | None:
    """The suggested replacement, following the list further when that one is gone too."""
    name, seen = entry.get("replacement"), set()
    while name in models and name not in seen:
        seen.add(name)
        later = models[name]
        shutdown = later.get("shutdown")
        if not (later.get("replacement") and shutdown and datetime.date.fromisoformat(shutdown) <= today):
            break
        name = later["replacement"]
    return name


def _status(entry: dict, models: dict, today: datetime.date):
    """Return (rule, severity, note) for a model that is on a retirement list."""
    shutdown, redirect = entry.get("shutdown"), entry.get("redirect")
    passed = shutdown is not None and datetime.date.fromisoformat(shutdown) <= today
    replacement = _replacement(entry, models, today)
    use = f"; use {replacement}" if replacement else ""
    if redirect and (passed or shutdown is None):
        since = f" since {_day(shutdown)}" if shutdown else ""
        return "redirected-model", "medium", f"answered by {redirect}{since}"
    if passed:
        return "retired-model", "high", f"shut down {_day(shutdown)}{use}"
    if shutdown is None:
        return "deprecated-model", "medium", f"deprecated, no shutdown date announced{use}"
    left = (datetime.date.fromisoformat(shutdown) - today).days
    change = f"answered by {redirect} from" if redirect else "shuts down"
    note = f"{change} {_day(shutdown)} ({left} day{'' if left == 1 else 's'} left){'' if redirect else use}"
    return "deprecated-model", "high" if left <= SOON_DAYS and not redirect else "medium", note


def check(components: list[Component], today: datetime.date) -> list[Finding]:
    providers = retirements()["providers"]
    findings = []
    for component in components:
        found = []
        models = providers.get(component.provider, {}).get("models", {})
        entry = models.get(component.id.lower())
        if entry:
            found.append(_status(entry, models, today))
        if component.provider not in NOT_HOSTED and component.id.lower().endswith(FLOATING):
            found.append(("floating-model", "medium", None))
        # a name that is only mentioned (a sample response, a tokenizer list) is not a request that can fail
        called = [e for e in component.evidence if not e.rule.endswith(".reference")]
        for rule, severity, note in found:
            findings += [Finding(rule, severity, e, component.id, note=note) for e in called]
    return findings


def list_note(components: list[Component], today: datetime.date) -> str | None:
    """Say how old the retirement list is, when the scan found models it covers."""
    data = retirements()
    if not any(c.provider in data["providers"] for c in components):
        return None
    note = f"Retirement dates cover the OpenAI, Anthropic and Google (Gemini API) lists as of {_day(data['checked'])}."
    if (today - datetime.date.fromisoformat(data["checked"])).days > STALE_DAYS:
        note += " That is over 90 days old: update aimanifest."
    return note + "\nA model without a warning is not confirmed to be available: older ones can be missing from those pages."
