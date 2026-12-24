"""Reading, combining and writing src/aimanifest/data/models.json, for the two updaters.

update_models.py owns the names (tier official and community). update_retirements.py owns the lifecycle
fields (status, shutdown, replacement, redirect). Each reads the other's part from the file as it is, so one
can run without the other, and a file is only written when it passes aimanifest.data.validate().
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

from aimanifest.data import LIFECYCLE_FIELDS, SCHEMA_VERSION, validate  # noqa: E402

PATH = ROOT / "src" / "aimanifest" / "data" / "models.json"
SHRINK = 0.95  # a rebuild with fewer than this share of the old models is refused


def load() -> dict:
    if not PATH.exists():
        sys.exit(f"{PATH} is missing; restore it from git before running an updater")
    return json.loads(PATH.read_text(encoding="utf-8"))


def names_of(document: dict) -> dict:
    """{name: (tier, provider)} for the names of tier official and community."""
    return {name: (record["tier"], record["provider"]) for name, record in document["models"].items()
            if record["tier"] in ("official", "community")}


def lifecycle_of(document: dict) -> dict:
    """{provider: {name: {shutdown, replacement, redirect}}} for every deprecated model."""
    found = {}
    for name, record in document["models"].items():
        if record.get("status"):
            found.setdefault(record["provider"], {})[name] = {k: record[k] for k in LIFECYCLE_FIELDS if k in record}
    return found


def combine(names: dict, lifecycle: dict, sources: dict, checked: dict) -> dict:
    """One document from the names and the lifecycle fields.

    A model only on a deprecation page gets tier `lifecycle`. When a community list could not say who makes
    a model ("unknown") but the deprecation page can, the page's provider is used. Any other disagreement
    stops the run: it needs a person to look.
    """
    models = {name: {"provider": provider, "tier": tier} for name, (tier, provider) in names.items()}
    for provider, entries in lifecycle.items():
        for name, fields in entries.items():
            record = models.setdefault(name, {"provider": provider, "tier": "lifecycle"})
            if "status" in record:
                sys.exit(f"{name}: listed as deprecated for two providers ({record['provider']}, {provider})")
            if record["provider"] == "unknown":
                record["provider"] = provider
            elif record["provider"] != provider:
                sys.exit(f"{name}: the names say {record['provider']} but the deprecation page says {provider}")
            record["status"] = "deprecated"
            record.update({k: v for k, v in fields.items() if k in LIFECYCLE_FIELDS and v})
    return {"schema_version": SCHEMA_VERSION, "checked": checked, "sources": sources,
            "models": dict(sorted(models.items()))}


def save(document: dict, previous: dict | None = None, allow_shrink: bool = False) -> None:
    problems = validate(document)
    if problems:
        sys.exit("models.json would be invalid, nothing written:\n  " + "\n  ".join(problems[:10]))
    if previous and not allow_shrink and len(document["models"]) < SHRINK * len(previous["models"]):
        sys.exit(f"{len(document['models'])} models against {len(previous['models'])} before: that is a drop of more "
                 f"than {round((1 - SHRINK) * 100)}%, so nothing was written. Look at the sources, then run again "
                 f"with --allow-shrink if the drop is real.")
    lines = ["{", f'"schema_version": {document["schema_version"]},',
             f'"checked": {json.dumps(document["checked"])},',
             f'"sources": {json.dumps(document["sources"])},', '"models": {']
    models = [f"{json.dumps(name)}: {json.dumps(record)}" for name, record in document["models"].items()]
    lines += [line + "," for line in models[:-1]] + models[-1:] + ["}", "}"]
    PATH.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {PATH} ({len(document['models'])} models, {PATH.stat().st_size // 1024} KB)")
