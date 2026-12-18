# Privacy, safety and exit codes

For a short overview, see the [README](../README.md).

## Privacy

- A normal scan makes no network calls. Only `--online` does, and it sends model names only.
- Terminal output strips control characters from scanned text.

## Scanning untrusted code

- Scanned code is parsed, never imported or executed.
- Symbolic links and Windows junctions are not followed, and are listed as skipped; devices and pipes are never opened.
- Folders skipped by name (such as `node_modules`, `.venv`, `build`, `dist`, `.github`) are listed at the end of the report.
- A Python file over 2 MB, or another file over 5 MB, is skipped and listed in the report (notebook outputs are dropped before the limit is applied).
- A file that cannot be read is skipped and listed in the report (and in CycloneDX output); one bad file never stops the scan. Because a skipped file can hide models and risks, `--strict` turns it into a failure.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | A risk at or above `--fail-on` was found, or, with `--strict`, a file or folder could not be read |
| 2 | The tool could not do what was asked: a bad path or file type, an unwritable output, or an internal error |
| 130 | Interrupted |

A crash never uses exit code 1, so a CI job can tell it from a finding.
