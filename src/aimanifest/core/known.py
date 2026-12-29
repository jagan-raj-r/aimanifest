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


def _record(name: str) -> dict | None:
    models = data()["models"]
    key = name.lower()
    record = models.get(key)
    if record is None and ":" in key:  # Ollama writes name:tag, e.g. llama3.1:8b
        head = models.get(key.partition(":")[0])
        if head and head["provider"] == "ollama":
            return head
    return record


def level(name: str) -> str | None:
    """"official", "community" or None."""
    record = _record(name)
    return record["tier"] if record and record["tier"] != "lifecycle" else None


def match(value: str, collection: bool = False) -> tuple[str, str] | None:
    """(provider, name) when the string is a listed model name.

    In a list or table of names (`collection`), a bare Ollama name such as "mistral" does not count: it is an
    ordinary word, and a list of provider names would look like a table of models.
    """
    name = value.strip()
    if not level(name):
        return None
    provider = _record(name)["provider"]
    if collection and provider == "ollama" and ":" not in name:
        return None
    return provider, name
