# Using AI Manifest in CI

## GitHub Actions

From the first release that includes the SARIF format (after 0.1.1), the repository ships an action:

```yaml
name: AI Manifest
on: [pull_request]
permissions:
  contents: read
  security-events: write     # only to send risks to code scanning
jobs:
  aibom:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: jagan-raj-r/aimanifest@v0.2.0   # use the tag of the release you want
        with:
          fail-on: high
          baseline: .aimanifest-baseline.json  # optional, see below
```

It scans, writes the AI-BOM (`aimanifest.cdx.json`, CycloneDX), a Markdown report and a SARIF file, attaches them to
the run, shows the report on the job summary, sends the risks to GitHub code scanning, and then fails the job with the
exit code of the scan. Inputs: `path`, `fail-on`, `baseline`, `waivers`, `strict`, `upload-sarif`, `version`.

Without the action, the same in any CI system:

```
pip install aimanifest
aimanifest scan . --format cyclonedx -o aibom.json
aimanifest scan . --fail-on high --strict
```

## Turning it on for a project with old risks

A first run on an existing project often fails on risks nobody will fix this week. Accept today's risks, and fail only
on new ones:

```
aimanifest scan . --write-baseline .aimanifest-baseline.json      # once; commit the file
aimanifest scan . --baseline .aimanifest-baseline.json --fail-on high
```

A baseline matches on rule, file and model, not on the line, so moving code around does not bring old risks back.
For a risk you have looked at and accept for a while, use a waiver (`.aimanifest.toml`), which needs a reason and can
expire:

```toml
[[waiver]]
rule = "remote-code"
model = "org/model"
file = "examples/*"
reason = "Reviewed the model repository on 2027-01-05"
owner = "ml-platform"
expires = 2027-06-30
```

Or put `# aimanifest: ignore[rule-name]` on the line of the risk, or the line above it. The report always says how many
risks were left out and by which way, and names a waiver that has expired.

## What changed since the last run

```
aimanifest scan . --format cyclonedx -o new.json
aimanifest diff old.json new.json --fail-on-new
```

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Done; nothing at the `--fail-on` level |
| 1 | A risk at or above `--fail-on`; with `--strict`, a file that could not be read; with `--strict` or `--fail-on`, no file read at all; with `diff --fail-on-new`, a new risk |
| 2 | The tool could not do what was asked (bad path, unreadable baseline or waivers, internal error) |

Every exit code 1 prints its reason on stderr.
