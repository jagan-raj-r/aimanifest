"""The list of known model names, in two levels.

The names live in data/models.json, built by tools/update_models.py: `official` names come from the provider's
own SDK or documentation, `community` names from models.dev and LiteLLM. A model that is only on a provider's
deprecation page has tier `lifecycle`: it carries dates for the retirement checks but is not a known name. A name
is only looked up where the code already suggests a model; the list never turns arbitrary text into a model.
"""
import json
from functools import cache
from importlib import resources


@cache
def data() -> dict:
    return json.loads(resources.files("aimanifest.data").joinpath("models.json").read_text(encoding="utf-8"))


def level(name: str) -> str | None:
    """"official", "community" or None."""
    record = data()["models"].get(name.lower())
    return record["tier"] if record and record["tier"] != "lifecycle" else None


def match(value: str) -> tuple[str, str] | None:
    """(provider, name) when the string is a listed model name."""
    name = value.strip()
    return (data()["models"][name.lower()]["provider"], name) if level(name) else None
