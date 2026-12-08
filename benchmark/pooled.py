"""Pooled benchmark: scans every keyed repository and reports one combined score.

Usage:
  python benchmark/pooled.py <folder with the cloned repos> <output folder> [--save FILE] [--baseline FILE]
                             [--sample N] [--seed N] [-v]

The figure of merit is the pooled score over all repositories, not any single repository. Every repository
listed in registry.json has been read for its misses at some point, so the pooled score is a measure of
progress on known data, never a claim of accuracy on new code (see TESTING.md, "Rules for changes").

--save writes the results as JSON; --baseline compares with an earlier saved run and rejects a change that
lowers the pooled precision by more than one point.
"""
import argparse
import json
import os
import pathlib
import random
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from score import score  # noqa: E402  (after the path setup)
from aimanifest.detectors import names  # noqa: E402

PRECISION_DROP_LIMIT = 1.0  # percentage points


def load(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def scan(repo: pathlib.Path, out: pathlib.Path):
    environment = dict(os.environ, PYTHONPATH=str(ROOT / "src") + os.pathsep + os.environ.get("PYTHONPATH", ""))
    subprocess.run([sys.executable, "-m", "aimanifest", "scan", str(repo), "--format", "cyclonedx",
                    "-o", str(out.resolve())], check=True, env=environment, stdout=subprocess.DEVNULL)


def kind(entry) -> tuple[str, str]:
    """(hosted or open, python or other) for a required key entry, to report recall by category."""
    result = names.classify(entry["id"])
    hosted = "hosted" if result and result[0] not in ("hf-style", "api-catalog", "unknown") else "open/other"
    files = [loc.split(":")[0] for loc in entry["locations"]]
    language = "python" if any(f.endswith((".py", ".ipynb")) for f in files) else "other"
    return hosted, language


def evaluate(root: pathlib.Path, folder: pathlib.Path, labels: dict):
    rows = []
    for item in load(HERE / "registry.json")["repositories"]:
        key = load(HERE / item["key"])
        repo = root / key["repo"]
        out = folder / (key["repo"] + ".json")
        if not repo.is_dir():
            rows.append({"name": key["repo"], "missing": True})
            continue
        scan(repo, out)  # always the working tree, so a result is never stale
        found, wrong, unnamed = score(key, load(out), "cdxgen")
        reviewed = labels.get(key["repo"], {})
        omitted = {w for w in wrong if reviewed.get(w.removesuffix(" (wrong location)").lower()) == "real"}
        wrong = wrong - omitted
        by_id = {e["id"]: e for e in key["required"]}
        rows.append({
            "name": key["repo"], "role": item["role"], "first_run": item.get("first_run"),
            "required": len(by_id), "found": len(found), "wrong": len(wrong), "omitted": len(omitted),
            "missed": sorted(set(by_id) - found), "wrong_names": sorted(wrong),
            "categories": {" / ".join(c): [sum(1 for i, e in by_id.items() if kind(e) == c and i in found),
                                           sum(1 for e in by_id.values() if kind(e) == c)]
                           for c in sorted({kind(e) for e in by_id.values()})},
        })
    return rows


def pct(a, b):
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "n/a"


def totals(rows):
    done = [r for r in rows if not r.get("missing")]
    found, required = sum(r["found"] for r in done), sum(r["required"] for r in done)
    wrong = sum(r["wrong"] for r in done)
    cats = {}
    for r in done:
        for category, (hit, total) in r["categories"].items():
            cats.setdefault(category, [0, 0])
            cats[category][0] += hit
            cats[category][1] += total
    return {"found": found, "required": required, "wrong": wrong,
            "recall": 100 * found / required if required else 0,
            "precision": 100 * found / (found + wrong) if found + wrong else 0,
            "macro_recall": sum(100 * r["found"] / r["required"] for r in done) / len(done) if done else 0,
            "categories": cats}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repos")
    ap.add_argument("output")
    ap.add_argument("--save")
    ap.add_argument("--baseline")
    ap.add_argument("--sample", type=int, default=0, help="print N random wrong entries for hand review")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    folder = pathlib.Path(a.output)
    folder.mkdir(parents=True, exist_ok=True)
    labels = load(HERE / "extras-labels.json")["labels"]
    rows = evaluate(pathlib.Path(a.repos), folder, labels)

    print(f"{'repository':32} {'recall':14} {'precision':14} {'omitted by key':15} first run")
    for r in rows:
        if r.get("missing"):
            print(f"{r['name']:32} NOT CLONED")
            continue
        first = r["first_run"]
        note = f"{first['recall']}% / {first['precision']}% (tool {first['tool']})" if first else "-"
        print(f"{r['name']:32} {pct(r['found'], r['required']):14} {pct(r['found'], r['found'] + r['wrong']):14} "
              f"{r['omitted']:<15} {note}")
        if a.verbose:
            print("    missed:", r["missed"])
            print("    wrong: ", r["wrong_names"])
    total = totals(rows)
    print(f"{'POOLED':32} {pct(total['found'], total['required']):14} "
          f"{pct(total['found'], total['found'] + total['wrong']):14} (macro recall {total['macro_recall']:.0f}%)")
    for category, (hit, count) in total["categories"].items():
        print(f"    recall for {category:20} {pct(hit, count)}")
    print("\nThis is a score on repositories whose misses have been read. It is not an accuracy figure.")

    if a.sample:
        pool = [(r["name"], w) for r in rows if not r.get("missing") for w in r["wrong_names"]]
        random.Random(a.seed).shuffle(pool)
        print(f"\nHand review sample ({min(a.sample, len(pool))} of {len(pool)} wrong entries): label each real "
              "or not-model in extras-labels.json")
        for repo, name in pool[:a.sample]:
            print(f"    {repo}: {name}")

    if a.save:
        pathlib.Path(a.save).write_text(json.dumps({"rows": rows, "total": total}, indent=1), encoding="utf-8")
    if a.baseline:
        before = load(a.baseline)["total"]
        d_recall, d_precision = total["recall"] - before["recall"], total["precision"] - before["precision"]
        print(f"\nvs baseline: recall {d_recall:+.1f} points, precision {d_precision:+.1f} points")
        if d_precision < -PRECISION_DROP_LIMIT:
            print(f"REJECT: pooled precision fell by more than {PRECISION_DROP_LIMIT:.0f} point")
            sys.exit(1)
        print("OK: precision held")


if __name__ == "__main__":
    main()
