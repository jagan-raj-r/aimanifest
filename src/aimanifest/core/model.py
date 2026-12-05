"""Data shared by detectors and outputs."""
from dataclasses import dataclass, field


@dataclass(frozen=True, order=True)
class Evidence:
    file: str          # path relative to the scanned folder, with forward slashes
    line: int          # line in the file, or in the cell for notebooks
    rule: str
    cell: int | None = None

    def where(self) -> str:
        if self.cell is None:
            return f"{self.file}:{self.line}"
        return f"{self.file} (cell {self.cell}, line {self.line})"


@dataclass
class Component:
    id: str
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class ScanResult:
    components: list[Component]
    unresolved: list[Evidence]     # model loads whose name is only known at runtime
    skipped: list[str]             # files that could not be read
    files_scanned: int
