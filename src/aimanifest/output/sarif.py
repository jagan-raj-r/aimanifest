"""SARIF 2.1.0, the format GitHub code scanning and many security tools read.

One result per risk place, with the rule, a severity level (high is an error, medium a warning) and the file and
line. A risk without a line (a pickle weight file) points at the file.
"""
import json

from .. import __version__
from ..checks.rules import RULES
from ..core.model import ScanResult

SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
LEVEL = {"high": "error", "medium": "warning"}
HELP = "https://github.com/jagan-raj-r/aimanifest/blob/main/docs/RISKS.md"


def render(result: ScanResult) -> str:
    used = list(dict.fromkeys(f.rule for f in result.findings))
    rules = [{"id": rule, "name": rule, "shortDescription": {"text": RULES[rule][0][0].upper() + RULES[rule][0][1:]},
              "help": {"text": f"Fix: {RULES[rule][1]}."}, "helpUri": HELP,
              "properties": {"tags": ["ai-supply-chain"]}} for rule in used]
    results = []
    for f in result.findings:
        e = f.evidence
        message = RULES[f.rule][0][0].upper() + RULES[f.rule][0][1:]
        if f.model:
            message += f" (model: {f.model})"
        if f.note:
            message += f". {f.note[0].upper() + f.note[1:]}"
        location = {"artifactLocation": {"uri": e.file, "uriBaseId": "%SRCROOT%"}}
        if e.line:
            location["region"] = {"startLine": e.line}
        entry = {"ruleId": f.rule, "ruleIndex": used.index(f.rule), "level": LEVEL[f.severity],
                 "message": {"text": message + "."}, "locations": [{"physicalLocation": location}],
                 "partialFingerprints": {"aimanifest/v1": "|".join((f.rule, e.file, f.model or ""))}}
        if e.cell is not None:
            entry["properties"] = {"notebookCell": e.cell}
        results.append(entry)
    document = {"$schema": SCHEMA, "version": "2.1.0",
                "runs": [{"tool": {"driver": {"name": "aimanifest", "version": __version__,
                                              "informationUri": "https://github.com/jagan-raj-r/aimanifest",
                                              "rules": rules}},
                          "results": results}]}
    return json.dumps(document, indent=2)
