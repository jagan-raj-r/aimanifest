"""The list of known model names, in two levels.

known_models.json is built by tools/update_models.py: `official` names come from the provider's own SDK or
documentation, `community` names from models.dev and LiteLLM. A name is only looked up where the code
already suggests a model; the list never turns arbitrary text into a model.
"""
import json
from functools import cache
from importlib import resources


@cache
def data() -> dict:
    return json.loads(resources.files(__package__).joinpath("known_models.json").read_text(encoding="utf-8"))


def level(name: str) -> str | None:
    """"official", "community" or None."""
    key = name.lower()
    return next((kind for kind in ("official", "community") if key in data()[kind]), None)


def match(value: str) -> tuple[str, str] | None:
    """(provider, name) when the string is a listed model name."""
    name = value.strip()
    kind = level(name)
    return (data()[kind][name.lower()], name) if kind else None
