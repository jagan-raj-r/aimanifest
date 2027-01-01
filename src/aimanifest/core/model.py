"""Data shared by detectors and outputs."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Evidence:
    file: str          # path relative to the scanned folder, with forward slashes
    line: int          # line in the file, or in the cell for notebooks
    rule: str
    cell: int | None = None
    defined: str | None = None  # "file:line" where a variable got the value

    def where(self) -> str:
        if self.cell is None:
            text = f"{self.file}:{self.line}"
        else:
            text = f"{self.file} (cell {self.cell}, line {self.line})"
        # for a notebook cell the line numbers of two cells are not comparable, so the origin is not shown
        if self.cell is None and self.defined and self.defined != text:
            text += f"  [name set at {self.defined}]"
        return text


@dataclass
class Component:
    id: str
    provider: str
    evidence: list[Evidence] = field(default_factory=list)
    info: dict | None = None   # details from an online lookup
    listed: str | None = None  # "official" or "community" when the name is on the known-model list
    confidence: str = "high"   # "high", "medium" or "low"; see core/confidence.py
    use: str = "used"          # "used" or "mention"


@dataclass
class WeightFile:
    file: str
    size: int


@dataclass
class Finding:
    rule: str                  # a key of checks.rules.RULES
    severity: str              # "high" or "medium"
    evidence: Evidence
    model: str | None = None   # when the code shows which model is affected
    runtime: bool = False      # a model is loaded here, but its name is only known at run time
    note: str | None = None    # detail for this model, e.g. a retirement date


@dataclass
class ScanResult:
    components: list[Component]
    weight_files: list[WeightFile]
    unresolved: list[Evidence]     # model loads whose name is only known at runtime
    skipped: list[str]             # files that could not be read
    files_scanned: int
    findings: list[Finding] = field(default_factory=list)
    list_note: str | None = None   # how current the retirement list is
    online_note: str | None = None # what the online lookup found; None when it was not run
    hidden: int = 0                # models left out by --min-confidence
    ignored_folders: list[str] = field(default_factory=list)  # skipped by name, e.g. node_modules
    files_total: int = 0           # files that were looked at, read or not; 0 when not known
    unread_languages: dict[str, int] = field(default_factory=dict)  # files in languages not read yet, by language
    suppressed: dict[str, int] = field(default_factory=dict)  # risks left out, by reason: inline, baseline, waiver
    waiver_notes: list[str] = field(default_factory=list)      # waivers that no longer apply
