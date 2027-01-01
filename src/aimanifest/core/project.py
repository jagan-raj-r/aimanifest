"""Facts about the scanned project that a report names: its name and the git commit it was at.

The commit is read from the files in .git (no git program is run); when anything is missing, it is left out.
"""
from pathlib import Path


def commit(root: Path) -> str | None:
    """The full commit hash of HEAD in the repository that holds `root`, or None."""
    folder = root if root.is_dir() else root.parent
    for candidate in (folder, *folder.resolve().parents):
        git = candidate / ".git"
        if git.is_dir():
            try:
                head = (git / "HEAD").read_text(encoding="ascii").strip()
                if head.startswith("ref: "):
                    name = head[5:].strip()
                    path = git / name
                    if path.is_file():
                        head = path.read_text(encoding="ascii").strip()
                    else:
                        head = next((line.split()[0] for line in (git / "packed-refs").read_text().splitlines()
                                     if line.endswith(" " + name) and not line.startswith(("#", "^"))), "")
                return head if len(head) in (40, 64) and all(c in "0123456789abcdef" for c in head) else None
            except (OSError, UnicodeDecodeError, StopIteration):
                return None
        if git.exists():  # a worktree or submodule: .git is a file
            return None
    return None


def name(root: Path) -> str:
    return (root.resolve() if root.exists() else root).name or "project"
