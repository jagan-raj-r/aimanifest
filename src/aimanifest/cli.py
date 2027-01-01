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
from .checks import suppress
from .checks.rules import SEVERITIES
from .core import confidence, project
from .core.scanner import ScanError, scan
from .enrich import huggingface
from .output import cyclonedx, diff, jsonout, markdown, sarif, table, terminal

KEY = """columns in the report:
  Listed       official = named in the provider's own SDK or docs; community = named by models.dev or LiteLLM
  Confidence   high = used in a model setting, loader or call; medium = used but unfamiliar, or only
               mentioned and clearly a model; low = only mentioned and not clearly a model
  Use          used = the code loads or calls it (retirement checks apply); referenced = it only appears, for
               example in a table or a list of supported models
"""


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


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
    command = commands.add_parser("scan", help="list the AI models used in a folder", epilog=KEY,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    command.add_argument("path", nargs="?", default=".",
                         help="folder to scan, or one source file (default: the current folder)")
    command.add_argument("--format", choices=["table", "cyclonedx", "json", "sarif", "markdown"], default="table",
                         help="table (default) for people; cyclonedx for AI-BOM tools; sarif for GitHub code scanning; "
                              "json for scripts; markdown for a report to share")
    command.add_argument("--plain", action="store_true",
                         help="with --format table: the simple list layout, without tables or color")
    command.add_argument("-o", "--output", help="write the result to a file (UTF-8, tables in plain ASCII)")
    command.add_argument("--include-tests", action="store_true", help="also scan test files")
    command.add_argument("-v", "--verbose", action="store_true", help="show every location")
    command.add_argument("--fail-on", choices=SEVERITIES,
                         help="exit with code 1 if a risk of this severity or higher is found")
    command.add_argument("--baseline", metavar="FILE",
                         help="leave out the risks listed in this baseline file (made with --write-baseline)")
    command.add_argument("--write-baseline", metavar="FILE",
                         help="write today's risks to a baseline file, so that only new risks are reported later")
    command.add_argument("--waivers", metavar="FILE",
                         help=f"a TOML file of accepted risks, each with a reason and an expiry "
                              f"(default: {suppress.WAIVER_FILE} in the scanned folder, if it exists)")
    command.add_argument("--min-confidence", choices=confidence.LEVELS, default="low",
                         help="only list models at or above this confidence (default: all)")
    command.add_argument("--strict", action="store_true",
                         help="exit with code 1 if any file or folder could not be read")
    command.add_argument("--online", action="store_true",
                         help="ask huggingface.co for licenses and versions (sends it the model names)")
    compare = commands.add_parser("diff", help="compare two CycloneDX reports: new and gone models and risks")
    compare.add_argument("old", help="the earlier report (from --format cyclonedx)")
    compare.add_argument("new", help="the later report")
    compare.add_argument("--fail-on-new", action="store_true", help="exit with code 1 if the later report has new risks")
    args = parser.parse_args(argv)
    if args.command == "diff":
        try:
            text, fresh = diff.compare(Path(args.old), Path(args.new))
        except diff.DiffError as error:
            print(f"aimanifest: {error}", file=sys.stderr)
            return 2
        _emit(text)
        if args.fail_on_new and fresh:
            print(f"aimanifest: failing (--fail-on-new): {_count(fresh, 'new risk')}", file=sys.stderr)
            return 1
        return 0
    if args.plain and args.format != "table":
        parser.error("--plain only applies to --format table")

    root = Path(args.path)
    if not root.exists():
        print(f"aimanifest: path not found: {args.path}", file=sys.stderr)
        return 2
    try:
        result = scan(root, include_tests=args.include_tests)
        waivers = Path(args.waivers) if args.waivers else (root / suppress.WAIVER_FILE if root.is_dir() else None)
        if args.write_baseline:  # the baseline holds every risk, before any are left out
            suppress.write_baseline(Path(args.write_baseline), result.findings)
            print(f"Wrote baseline {args.write_baseline} ({_count(len(result.findings), 'risk place')})", file=sys.stderr)
        baseline = suppress.read_baseline(Path(args.baseline)) if args.baseline else None
        result = suppress.apply(result, root, baseline=baseline,
                                waivers_path=waivers if waivers and waivers.is_file() else None)
        # hide first, so a name the report leaves out is never sent to Hugging Face
        result = confidence.at_least(result, args.min_confidence)
        if args.online:
            huggingface.enrich(result)
        if args.format == "cyclonedx":
            text = cyclonedx.render(result, root)
        elif args.format == "json":
            text = jsonout.render(result)
        elif args.format == "sarif":
            text = sarif.render(result)
        elif args.format == "markdown":
            text = markdown.render(result, f"AI Manifest report: {project.name(root)}")
        else:
            width, boxes, color = table.screen(sys.stdout if not args.output else None)
            text = terminal.render(result, args.verbose, plain=args.plain, width=width, boxes=boxes, color=color)
        if args.output:
            try:
                Path(args.output).write_text(text + "\n", encoding="utf-8")
            except OSError as error:
                print(f"aimanifest: cannot write {args.output}: {error.strerror or error}", file=sys.stderr)
                return 2
            print(f"Wrote {args.output} ({_count(len(result.components), 'model')})")
        else:
            _emit(text)
    except (OSError, ScanError, suppress.SuppressError) as error:
        print(f"aimanifest: {error}", file=sys.stderr)
        return 2
    gating = args.strict or args.fail_on
    if gating and result.files_scanned == 0 and not result.weight_files:
        print("aimanifest: failing: no file was read, so nothing was checked", file=sys.stderr)
        return 1
    if args.strict and result.skipped:
        print(f"aimanifest: failing (--strict): {_count(len(result.skipped), 'file')} or folder(s) were not fully read",
              file=sys.stderr)
        return 1
    if args.fail_on:
        threshold = SEVERITIES.index(args.fail_on)
        failing = [f for f in result.findings if SEVERITIES.index(f.severity) >= threshold]
        if failing:
            print(f"aimanifest: failing (--fail-on {args.fail_on}): {_count(len(failing), 'risk place')} "
                  f"at {args.fail_on} or higher; see the RISKS list", file=sys.stderr)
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
