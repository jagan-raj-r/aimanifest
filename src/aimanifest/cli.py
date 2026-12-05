"""Command line entry point.

Exit codes: 0 success, 1 a risk at or above --fail-on was found, 2 tool or usage error.
"""
import argparse
import sys
from pathlib import Path

from . import __version__
from .checks.rules import SEVERITIES
from .core.scanner import scan
from .enrich import huggingface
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
    command.add_argument("--fail-on", choices=SEVERITIES,
                         help="exit with code 1 if a risk of this severity or higher is found")
    command.add_argument("--online", action="store_true",
                         help="ask huggingface.co for licenses and versions (sends it the model names)")
    args = parser.parse_args(argv)

    root = Path(args.path)
    if not root.exists():
        print(f"aimanifest: path not found: {args.path}", file=sys.stderr)
        return 2
    try:
        result = scan(root, include_tests=args.include_tests)
        if args.online:
            huggingface.enrich(result)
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
    if args.fail_on:
        threshold = SEVERITIES.index(args.fail_on)
        if any(SEVERITIES.index(f.severity) >= threshold for f in result.findings):
            return 1
    return 0
