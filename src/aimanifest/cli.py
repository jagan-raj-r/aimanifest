"""Command line entry point.

Exit codes: 0 success, 1 a risk at or above --fail-on was found (or, with --strict, something was not read), 2 the tool could not do what was asked
(a bad path or file type, an unwritable output file, or an internal error), 130 interrupted.
A crash never uses exit code 1, so a CI job can tell it from a finding.
"""
import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .checks.rules import SEVERITIES
from .core import confidence
from .core.scanner import ScanError, scan
from .enrich import huggingface
from .output import cyclonedx, terminal


def _emit(text: str):
    """Print the report. If the reader stops early (for example `| head`), stop quietly."""
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="replace")
        print(text)
        sys.stdout.flush()
    except BrokenPipeError:
        try:  # make the write at interpreter exit harmless too
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError, AttributeError):
            pass


def _run(argv) -> int:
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
    command.add_argument("--min-confidence", choices=confidence.LEVELS, default="low",
                         help="only list models at or above this confidence (default: all)")
    command.add_argument("--strict", action="store_true",
                         help="exit with code 1 if any file or folder could not be read")
    command.add_argument("--online", action="store_true",
                         help="ask huggingface.co for licenses and versions (sends it the model names)")
    args = parser.parse_args(argv)

    root = Path(args.path)
    if not root.exists():
        print(f"aimanifest: path not found: {args.path}", file=sys.stderr)
        return 2
    try:
        result = scan(root, include_tests=args.include_tests)
        # hide first, so a name the report leaves out is never sent to Hugging Face
        result = confidence.at_least(result, args.min_confidence)
        if args.online:
            huggingface.enrich(result)
        text = (cyclonedx.render(result) if args.format == "cyclonedx"
                else terminal.render(result, args.verbose))
        if args.output:
            Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(f"Wrote {args.output} ({len(result.components)} model(s))")
        else:
            _emit(text)
    except (OSError, ScanError) as error:
        print(f"aimanifest: {error}", file=sys.stderr)
        return 2
    if args.strict and result.skipped:
        return 1
    if args.fail_on:
        threshold = SEVERITIES.index(args.fail_on)
        if any(SEVERITIES.index(f.severity) >= threshold for f in result.findings):
            return 1
    return 0


def main(argv=None) -> int:
    try:
        return _run(argv)
    except KeyboardInterrupt:
        print("aimanifest: interrupted", file=sys.stderr)
        return 130
    except Exception as error:  # a bug: say so briefly, and do not look like "a risk was found"
        print(f"aimanifest: internal error ({type(error).__name__}: {error}). This is a bug; please report it.",
              file=sys.stderr)
        return 2
