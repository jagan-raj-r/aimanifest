"""The model data that ships with aimanifest: models.json, described by models.schema.json.

One record per model name. A record says who makes the model (`provider`), how the name came to be listed
(`tier`) and, for a model the provider has deprecated, `status`, `shutdown`, `replacement` and `redirect`.

validate() is the check the updaters run before a file is written and the tests run on the file that ships.
It needs only the standard library, and it enforces the same rules as models.schema.json.
"""
import datetime
import re

SCHEMA_VERSION = 1
TIERS = ("official", "community", "lifecycle")
# official   named in the provider's own SDK or documentation
# community  named by models.dev or LiteLLM
# lifecycle  only on a provider's deprecation page: it carries dates, but is not used to recognise names
STATUSES = ("deprecated",)
LIFECYCLE_FIELDS = ("shutdown", "replacement", "redirect")
FIELDS = {"provider", "tier", "status", *LIFECYCLE_FIELDS}
NAME = re.compile(r"[^\s\x00-\x1f\x7f]{1,200}")
TEXT = re.compile(r"[^\x00-\x1f\x7f]{1,200}")  # a replacement can name two models: "a or b"
PROVIDER = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")


def _date(value) -> bool:
    try:
        return isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is not None \
            and bool(datetime.date.fromisoformat(value))
    except ValueError:
        return False


def _urls(value) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(u, str) and u.startswith("https://") and " " not in u for u in value)


def validate(document) -> list[str]:
    """Every way the document breaks the rules, as short sentences. An empty list means it is valid."""
    if not isinstance(document, dict):
        return ["the file must hold one object"]
    problems = []
    if set(document) != {"schema_version", "checked", "sources", "models"}:
        problems.append("top-level keys must be exactly schema_version, checked, sources and models")
    if document.get("schema_version") != SCHEMA_VERSION:
        problems.append(f"schema_version must be {SCHEMA_VERSION}")
    checked = document.get("checked")
    if not (isinstance(checked, dict) and set(checked) == {"names", "retirements"}
            and all(_date(v) for v in checked.values())):
        problems.append("checked must give a YYYY-MM-DD date for names and for retirements")
    sources = document.get("sources")
    covered = set()
    if not (isinstance(sources, dict) and set(sources) == {"names", "retirements"}
            and _urls(sources["names"]) and isinstance(sources["retirements"], dict)
            and sources["retirements"] and all(_urls(v) for v in sources["retirements"].values())):
        problems.append("sources must list https addresses for names and, per provider, for retirements")
    else:
        covered = set(sources["retirements"])
    models = document.get("models")
    if not isinstance(models, dict) or not models:
        return problems + ["models must be a non-empty object"]
    for name, record in models.items():
        where = f"model {name!r}"
        if not (isinstance(name, str) and NAME.fullmatch(name) and name == name.lower()):
            problems.append(f"{where}: the name must be lower case, with no spaces or control characters")
        if not isinstance(record, dict):
            problems.append(f"{where}: the record must be an object")
            continue
        if set(record) - FIELDS:
            problems.append(f"{where}: unknown fields {sorted(set(record) - FIELDS)}")
        if not (isinstance(record.get("provider"), str) and PROVIDER.fullmatch(record["provider"])):
            problems.append(f"{where}: provider must be a short lower-case word")
        if record.get("tier") not in TIERS:
            problems.append(f"{where}: tier must be one of {', '.join(TIERS)}")
        status = record.get("status")
        if status is not None and status not in STATUSES:
            problems.append(f"{where}: status must be {' or '.join(STATUSES)}")
        has_dates = any(field in record for field in LIFECYCLE_FIELDS)
        if (has_dates or record.get("tier") == "lifecycle") and status is None:
            problems.append(f"{where}: shutdown, replacement, redirect and the lifecycle tier need a status")
        if status is not None and record.get("provider") not in covered:
            problems.append(f"{where}: no retirement source is listed for provider {record.get('provider')!r}")
        if "shutdown" in record and not _date(record["shutdown"]):
            problems.append(f"{where}: shutdown must be a YYYY-MM-DD date")
        if "redirect" in record and not (isinstance(record["redirect"], str) and NAME.fullmatch(record["redirect"])):
            problems.append(f"{where}: redirect must be a model name")
        if "replacement" in record and not (isinstance(record["replacement"], str)
                                            and TEXT.fullmatch(record["replacement"])):
            problems.append(f"{where}: replacement must be a model name, or two names joined by ' or '")
    return problems
