"""Compares two folders of CycloneDX outputs (before and after a change) and prints what moved.

Usage: python compare_runs.py <before folder> <after folder>

For each repository whose result changed it lists models added (+) and removed (-), and how the number of
risks per rule changed. Read every added model: a change that adds many models can also add false results.
"""
import json
import pathlib
import sys
from collections import Counter


def load(path: pathlib.Path):
    document = json.loads(path.read_text(encoding="utf-8"))
    models, risks = set(), Counter()
    holders = [document] + document.get("components", [])
    for component in document.get("components", []):
        if component.get("type") == "machine-learning-model":
            name = (component["group"] + "/" if component.get("group") else "") + component["name"]
            provider = next((p["value"] for p in component.get("properties", []) if p["name"] == "aimanifest:provider"), "?")
            models.add(f"{name}  [{provider}]")
    for holder in holders:
        for prop in holder.get("properties", []):
            if prop["name"] == "aimanifest:risk":
                risks[json.loads(prop["value"])["rule"]] += 1
    return models, risks


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    before, after = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    changed = 0
    for old in sorted(before.glob("*.json")):
        new = after / old.name
        if not new.exists():
            print(f"{old.stem}: missing in the second folder")
            continue
        (models_a, risks_a), (models_b, risks_b) = load(old), load(new)
        moved = {rule: (risks_a[rule], risks_b[rule]) for rule in set(risks_a) | set(risks_b)
                 if risks_a[rule] != risks_b[rule]}
        if models_a == models_b and not moved:
            continue
        changed += 1
        print(f"{old.stem}: {len(models_a)} -> {len(models_b)} models")
        for name in sorted(models_b - models_a):
            print("  +", name)
        for name in sorted(models_a - models_b):
            print("  -", name)
        for rule, (a, b) in sorted(moved.items()):
            print(f"  risk {rule}: {a} -> {b}")
    print(f"{changed} repository result(s) changed")


if __name__ == "__main__":
    main()
