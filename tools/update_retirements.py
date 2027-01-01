"""Rebuilds the deprecation fields in src/aimanifest/data/models.json from the providers' official pages. The
names of the same file are left as they are (see update_models.py).

Usage: python tools/update_retirements.py            download the pages now
       python tools/update_retirements.py --only bedrock
                                                     refresh one provider and keep the others as they are
       python tools/update_retirements.py DIR DATE   read openai.md, anthropic.md, google.md and
                                                     google-changelog.md from DIR, saved on DATE

Review the difference before committing. The script stops if a page yields far fewer models than
expected, which usually means its layout changed. A rebuild that drops more than 5% of the models writes
nothing unless --allow-shrink is given.
"""
import datetime
import json
import pathlib
import re
import sys
from html.parser import HTMLParser
import modeldata
from fetch_page import fetch_page

SOURCES = {
    "openai": "https://developers.openai.com/api/docs/deprecations.md",
    "anthropic": "https://platform.claude.com/docs/en/about-claude/model-deprecations.md",
    "google": "https://ai.google.dev/gemini-api/docs/deprecations.md.txt",
    # older shutdowns that are no longer on the deprecations page
    "google-changelog": "https://ai.google.dev/gemini-api/docs/changelog.md.txt",
    # an HTML page, not Markdown; the models with an announced end-of-life (EOL) date, by model ID
    "bedrock": "https://docs.aws.amazon.com/bedrock/latest/userguide/model-lifecycle-legacy.html",
}
MINIMUM = {"openai": 80, "anthropic": 15, "google": 40, "bedrock": 20}
# provider names as the data file and the detectors use them
PROVIDER = {"bedrock": "aws-bedrock"}
BEDROCK_ID = re.compile(r"[a-z0-9][a-z0-9.-]*\.[a-z0-9][a-z0-9._-]*(?::\d+)?")
NAME = re.compile(r"`([a-z][a-z0-9.-]*[a-z0-9])`")
DATE = re.compile(r"\b([A-Z][a-z]{2,8})\.? (\d{1,2}), (\d{4})\b")
ROUTED = re.compile(r"rout(?:e|es|ing)\b[^`]*?\bto\s+`([^`]+)`")


def date_in(text):
    match = DATE.search(text)
    if not match:
        return None
    return datetime.datetime.strptime(f"{match[1][:3]} {match[2]} {match[3]}", "%b %d %Y").date().isoformat()


def entry(shutdown, replacement=(), redirect=None):
    found = {"shutdown": shutdown}
    if replacement:
        found["replacement"] = " or ".join(replacement[:2])
    if redirect:
        found["redirect"] = redirect
    return found


def table_rows(text):
    """Cells of every Markdown pipe table row."""
    for line in text.split("\n"):
        if line.startswith("|"):
            yield [cell.strip() for cell in line.strip().strip("|").split("|")]


def openai(text):
    models = {}
    for heading, body in re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        if heading not in ("Upcoming deprecations", "Past deprecations"):
            continue
        for cells in table_rows(body):
            if len(cells) < 3 or "Earliest estimate" in cells[0]:
                continue
            shutdown = date_in(cells[0])
            affected = cells[2 - 1]
            if not shutdown or "fine-tuning" in affected.lower():
                continue
            replacement = NAME.findall(cells[3 - 1] if heading == "Past deprecations" else cells[3])
            for name in NAME.findall(affected):
                models.setdefault(name, entry(shutdown, replacement))  # the newest notice comes first
    return models


def anthropic(text):
    models = {}
    for cells in table_rows(text):
        # model status table: name, state, deprecated on, retirement date
        if len(cells) == 4 and cells[0].startswith("claude-") and cells[1] in ("Deprecated", "Retired"):
            models[cells[0]] = entry(date_in(cells[3]))
    for section in re.split(r"^### ", text, flags=re.M)[1:]:
        here = []
        for cells in table_rows(section.split("\n## ")[0]):
            if len(cells) == 3 and date_in(cells[0]):
                for name in NAME.findall(cells[1]):
                    models[name] = entry(date_in(cells[0]), NAME.findall(cells[2]))
                    here.append(name)
        for alias in re.findall(r"This retirement includes `([^`]+)`", section):
            if here:
                models[alias] = models[here[0]]
    return models


class _HtmlTables(HTMLParser):
    """Rows of every HTML table, each row a list of cell texts."""

    def __init__(self):
        super().__init__()
        self.tables, self._row, self._cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None and self.tables:
            self.tables[-1].append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def google_tables(text):
    """Tables of the page, whether written as `{% table %}` blocks (older layout) or as HTML tables."""
    for table in re.findall(r"\{% table %\}(.*?)\{% /table %\}", text, re.S):
        rows = []
        for block in re.split(r"^\s*---\s*$", table, flags=re.M):
            cells = []
            for line in block.split("\n"):
                if re.match(r"\s*\*(?:\s|$)", line):
                    cells.append(line.split("*", 1)[1].strip())
                elif cells and line.strip():
                    cells[-1] += " " + line.strip()
            rows.append(cells)
        yield rows
    parser = _HtmlTables()
    parser.feed(text)
    yield from parser.tables


def google(text):
    models = {}
    for rows in google_tables(text):
        if not rows or not rows[0] or rows[0][0] != "Model":
            continue
        for cells in rows[1:]:
            if len(cells) < 3:
                continue
            note = cells[3] if len(cells) > 3 else ""
            shutdown, routed = date_in(cells[2]), ROUTED.search(note)
            names = NAME.findall(cells[0])
            if names and (shutdown or routed):
                replacement = NAME.findall(note.split("(")[0])
                models[names[0]] = entry(shutdown, replacement, routed[1] if routed else None)
    return models


def bedrock(text):
    """Amazon Bedrock model IDs with an EOL date. A model's EOL date differs by Region, and the data file holds one
    date per model, so the earliest is kept: the model can stop working from that day in some Region."""
    parser = _HtmlTables()
    parser.feed(text)
    models = {}
    for rows in parser.tables:
        header = rows[0] if rows else []
        if "Model ID" not in header or "EOL date" not in header:
            continue
        where, when = header.index("Model ID"), header.index("EOL date")
        current = None
        for cells in rows[1:]:
            if len(cells) == len(header):  # a full row: provider, name, ID, Regions, dates
                current = cells[where] if BEDROCK_ID.fullmatch(cells[where]) else None
                eol = date_in(cells[when])
            else:  # a further Region of the same model: the first three cells were merged into the row above
                eol = date_in(cells[when - where - 1]) if len(cells) > when - where - 1 else None
            if current and eol:
                found = models.get(current.lower())
                if not found or eol < found["shutdown"]:
                    models[current.lower()] = entry(eol)
    return models


def google_changelog(text):
    """Models the release notes list as already shut down. Only names written in such a list count."""
    models = {}
    for section in re.split(r"^## ", text, flags=re.M)[1:]:
        lines = section.split("\n")
        shutdown = date_in(lines[0])
        if not shutdown:
            continue
        listing = False
        for line in lines[1:]:
            if re.match(r"\*\s", line):  # a top level bullet starts or ends a list
                listing = bool(re.search(r"following\b.*\bmodels?\b.*\b(?:are|is)\b(?: now)? shut ?down", line, re.I))
            elif listing and re.match(r"\s+[-*]\s", line):
                name = NAME.search(line)
                if name:
                    models.setdefault(name[1], entry(shutdown))
    return models


def main():
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    wanted = {name: url for name, url in SOURCES.items()
              if not only or name == only or (only == "google" and name == "google-changelog")}
    arguments = [a for a in sys.argv[1:] if not a.startswith("--") and a != only]
    if len(arguments) == 2:
        folder, checked = pathlib.Path(arguments[0]), arguments[1]
        pages = {name: (folder / f"{name}.md").read_text(encoding="utf-8") for name in wanted}
    else:
        checked = datetime.date.today().isoformat()
        pages = {}
        for name, url in wanted.items():
            pages[name] = fetch_page(url, 60)
    previous = modeldata.load()
    providers = {}
    if only:  # the other providers stay exactly as they are in the file
        for provider, entries in modeldata.lifecycle_of(previous).items():
            if PROVIDER.get(only, only) != provider:
                providers[provider] = {"sources": previous["sources"]["retirements"][provider], "models": entries}
        checked = previous["checked"]["retirements"]  # one date for the file: a partial refresh does not move it
    for name, parse in (("openai", openai), ("anthropic", anthropic), ("google", google), ("bedrock", bedrock)):
        if name not in pages:
            continue
        models = parse(pages[name])
        if len(models) < MINIMUM[name]:
            sys.exit(f"{name}: only {len(models)} models found; the page layout may have changed")
        sources = [SOURCES[name]]
        if name == "google":
            older = google_changelog(pages["google-changelog"])
            if not older:
                sys.exit("google-changelog: no shut down models found; the page layout may have changed")
            added = {k: v for k, v in older.items() if k not in models}
            print(f"google-changelog: {len(added)} more: {', '.join(sorted(added))}")
            models.update(added)
            sources.append(SOURCES["google-changelog"])
        providers[PROVIDER.get(name, name)] = {"sources": sources, "models": dict(sorted(models.items()))}
        print(f"{name}: {len(models)} models")
    document = modeldata.combine(modeldata.names_of(previous),
                                 {name: found["models"] for name, found in providers.items()},
                                 {**previous["sources"], "retirements": {n: f["sources"] for n, f in providers.items()}},
                                 {**previous["checked"], "retirements": checked})
    modeldata.save(document, previous, allow_shrink="--allow-shrink" in sys.argv)


if __name__ == "__main__":
    main()
