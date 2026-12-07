"""Shows the source line behind each location of the named models in an answer key.

Usage: python show_lines.py <key.json> <repository folder> <model id> [<model id> ...]

Use it on the models a run missed, to see why: the line shows which shape the detector did not handle
(a dictionary key, an unusual name, a default inside a call, and so on). Notebook locations are written
file.ipynb:cellN in the keys.
"""
import json
import pathlib
import sys


def line_at(repo: pathlib.Path, location: str) -> str:
    file, _, where = location.rpartition(":")
    path = repo / (file or location)
    text = path.read_text(encoding="utf-8", errors="replace")
    if where.startswith("cell"):
        cells = json.loads(text)["cells"]
        source = cells[int(where[4:])]["source"]
        return ("".join(source) if isinstance(source, list) else source).strip().split("\n")[0][:150]
    return text.split("\n")[int(where) - 1].strip()[:150]


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    key = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
    repo, wanted = pathlib.Path(sys.argv[2]), set(sys.argv[3:])
    for entry in key["required"]:
        if entry["id"] in wanted:
            print(f"## {entry['id']} ({len(entry['locations'])} location(s))")
            for location in entry["locations"][:3]:
                try:
                    print(f"    {location} | {line_at(repo, location)}")
                except (OSError, ValueError, IndexError, KeyError) as error:
                    print(f"    {location} | could not read: {type(error).__name__}")


if __name__ == "__main__":
    main()
