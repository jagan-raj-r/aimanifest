"""Checks for hosted models: retired, deprecated, redirected and floating names.

The retirement fields of data/models.json are built from the providers' official pages by
tools/update_retirements.py. The dates apply to the provider's own API. Cloud platforms that resell these models
can use other dates.
"""
import datetime
import re

from ..core import known
from ..core.model import Component, Evidence, Finding

SOON_DAYS = 30
STALE_DAYS = 90
FLOATING = ("-latest", ":latest")
# a Bedrock cross-Region inference profile is the model's ID with a prefix: us.anthropic.claude-...
BEDROCK_PREFIXES = ("us.", "eu.", "apac.", "au.", "jp.", "ca.", "global.", "us-gov.")
# not a hosted API: a local runtime has no provider-side "latest" and no provider retirement dates
NOT_HOSTED = {"hf-style", "unknown", "download", "ollama"}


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


def _sites(evidence: list) -> list:
    """One place per name. A name held in a variable is reported where it is written, not at every use,
    because that is where it is fixed."""
    sites = {}
    for e in evidence:
        where = e
        # "file:line" for a Python file, "file cell N:line" for a variable set in an earlier notebook cell
        match = re.fullmatch(r"(.+?)(?: cell (\d+))?:(\d+)", e.defined or "")
        if match:
            # a cell number belongs to the notebook that holds it, never to another file the name came from
            cell = int(match[2]) if match[2] else (e.cell if match[1] == e.file else None)
            where = Evidence(match[1], int(match[3]), e.rule, cell)
        sites.setdefault((where.file, where.cell, where.line), where)
    return list(sites.values())


def check(components: list[Component], today: datetime.date) -> list[Finding]:
    models = known.data()["models"]
    findings = []
    for component in components:
        found = []
        name = component.id.lower()
        if component.provider == "aws-bedrock" and name.startswith(BEDROCK_PREFIXES):
            name = name.split(".", 1)[1]
        entry = models.get(name)
        if entry and entry.get("status") and entry["provider"] == component.provider:
            rule, severity, note = _status(entry, models, today)
            if component.provider == "aws-bedrock":  # one date per model, though Bedrock sets dates per Region
                note += " (the earliest Region's date)"
            found.append((rule, severity, note))
        if component.provider not in NOT_HOSTED and component.id.lower().endswith(FLOATING):
            found.append(("floating-model", "medium", None))
        # a name that is only mentioned (a sample response, a tokenizer list) is not a request that can fail
        called = _sites([e for e in component.evidence if not e.rule.endswith(".reference")])
        for rule, severity, note in found:
            findings += [Finding(rule, severity, e, component.id, note=note) for e in called]
    return findings


def list_note(components: list[Component], today: datetime.date) -> str | None:
    """Say how old the retirement list is, when the scan found models it covers."""
    data = known.data()
    if not any(c.provider in data["sources"]["retirements"] for c in components):
        return None
    checked = data["checked"]["retirements"]
    bedrock = " and Amazon Bedrock's end-of-life list" if "aws-bedrock" in data["sources"]["retirements"] else ""
    note = f"Retirement dates cover the OpenAI, Anthropic and Google (Gemini API) lists{bedrock} as of {_day(checked)}."
    if (today - datetime.date.fromisoformat(checked)).days > STALE_DAYS:
        note += " That is over 90 days old: update aimanifest."
    return note + "\nA model without a warning is not confirmed to be available: older ones can be missing from those pages."
