"""Scores a tool's CycloneDX output against the answer keys.
Usage: python score.py <folder with <key name>.json outputs> [--format cdxgen|ai-bom] [-v]"""
import argparse, json, pathlib, posixpath, re, sys

# files the tool reads: Python, notebooks, YAML, shell, JSON, TOML, .env files and Dockerfiles
EXT = (r"(\.(py|ipynb|ya?ml|sh|json|toml|env)$)|((^|/)\.env[^/]*$)"
       r"|((^|/)(docker|container)file[^/]*$)|(\.(docker|container)file$)")

def prop(c, name):
    return [p.get("value", "") for p in c.get("properties", []) if p.get("name") == name]

def locations(c, fmt):
    if fmt == "ai-bom":
        return [re.sub(r":\d+$", "", v) for v in prop(c, "trusera:source_location")]
    return [o.get("location", "").split("#")[0] for o in c.get("evidence", {}).get("occurrences", [])]

def relative(path, key):
    p = path.replace("\\", "/")
    if key["repo"] + "/" in p:
        p = p.split(key["repo"] + "/", 1)[1]
    return posixpath.normpath(p)

def in_scope(path, key):
    return bool(re.search(EXT, path, re.I)) and any(s == "." or path.startswith(s + "/") for s in key["scope"])

def claims(c, fmt):
    """Return the models a component claims, each as a list of equivalent names.
    An empty list means a model-typed entry that names no specific model."""
    if fmt == "ai-bom":
        # ai-bom also types SDKs and imports as models; only score entries that name a model.
        names = prop(c, "trusera:model_name")
        if c["name"].startswith("Model reference: "):
            names.append(c["name"].split(": ", 1)[1])
        return [[n] for n in sorted(set(names))]
    names = [c["name"]]
    if c.get("group"):
        names.append(c["group"] + "/" + c["name"])
    return [names]

def score(key, bom, fmt):
    ids = {n.lower(): e["id"] for e in key["required"] for n in [e["id"], *e["aliases"]]}
    files = {e["id"]: {loc.split(":cell")[0] if ":cell" in loc else loc.rsplit(":", 1)[0]
                       for loc in e["locations"]} for e in key["required"]}
    optional = {o.lower() for o in key["optional"]}
    found, wrong, unnamed = set(), set(), 0
    for c in bom.get("components", []):
        if c.get("type") != "machine-learning-model":
            continue
        where = {relative(p, key) for p in locations(c, fmt)}
        where = {p for p in where if in_scope(p, key)}
        if not where:
            continue
        found_claims = claims(c, fmt)
        unnamed += not found_claims
        for names in found_claims:
            low = [n.lower() for n in names]
            hit = {ids[n] for n in low if n in ids}
            if hit:
                # A right name only counts if the tool saw it in a file that really contains it.
                good = {i for i in hit if files[i] & where}
                found.update(good)
                if not good:
                    wrong.add(low[0] + " (wrong location)")
            elif not any(n in optional for n in low):
                wrong.add(low[0])
    return found, wrong, unnamed

def pct(a, b):
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "n/a"

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("outputs")
    ap.add_argument("--format", choices=["cdxgen", "ai-bom"], default="cdxgen")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--keys", default=str(pathlib.Path(__file__).parent / "keys"), help="folder of answer keys")
    a = ap.parse_args()
    T = dict(found=0, wrong=0, req=0, f1=0, r1=0)
    missing = []
    for kp in sorted(pathlib.Path(a.keys).glob("*.json")):
        key = json.loads(kp.read_text(encoding="utf-8"))
        out = pathlib.Path(a.outputs) / kp.name
        if out.exists():
            bom = json.loads(out.read_text(encoding="utf-8"))
        else:
            missing.append(kp.stem)
            bom = {}
        found, wrong, unnamed = score(key, bom, a.format)
        req = {e["id"] for e in key["required"]}
        # entries whose files are of a kind the tool reads; older keys say so with "v01"
        v01 = {e["id"] for e in key["required"]
               if e.get("v01", any(re.search(EXT, loc.split(":cell")[0].rsplit(":", 1)[0], re.I)
                                   for loc in e["locations"]))}
        print(f"{kp.stem:16} recall {pct(len(found), len(req)):14} files-it-reads {pct(len(found & v01), len(v01)):14} "
              f"precision {pct(len(found), len(found) + len(wrong)):14} unnamed-model entries {unnamed}")
        if a.verbose:
            print("   missed:", sorted(req - found)); print("   wrong:", sorted(wrong))
        T["found"] += len(found); T["wrong"] += len(wrong); T["req"] += len(req)
        T["f1"] += len(found & v01); T["r1"] += len(v01)
    print(f"{'TOTAL':16} recall {pct(T['found'], T['req']):14} files-it-reads {pct(T['f1'], T['r1']):14} "
          f"precision {pct(T['found'], T['found'] + T['wrong'])}")
    if missing:
        sys.exit(f"INCOMPLETE: no output for {', '.join(missing)}; totals are not comparable")
