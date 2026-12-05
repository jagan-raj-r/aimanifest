"""Command line entry point. Exit codes: 0 success, 2 tool or usage error."""
import argparse
import sys
from pathlib import Path

from . import __version__
from .core.scanner import scan
from .output import cyclonedx, terminal


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="aimanifest", description="Know what AI is inside your code.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("scan", help="list the AI models used in a folder")
    command.add_argument("path", nargs="?", default=".")
    command.add_argument("--format", choices=["table", "cyclonedx"], default="table")
    command.add_argument("-o", "--output", help="write the result to a file")
    command.add_argument("--include-tests", action="store_true", help="also scan test files")
    command.add_argument("-v", "--verbose", action="store_true", help="show every location")
    args = parser.parse_args(argv)

    root = Path(args.path)
    if not root.exists():
        print(f"aimanifest: path not found: {args.path}", file=sys.stderr)
        return 2
    try:
        result = scan(root, include_tests=args.include_tests)
        text = (cyclonedx.render(result) if args.format == "cyclonedx"
                else terminal.render(result, args.verbose))
        if args.output:
            Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(f"Wrote {args.output} ({len(result.components)} model(s))")
        else:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(errors="replace")
            print(text)
    except OSError as error:
        print(f"aimanifest: {error}", file=sys.stderr)
        return 2
    return 0
