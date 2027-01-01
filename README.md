# AI Manifest

Know what AI is inside your code.

AI Manifest scans a codebase and lists the AI models it uses: which model, which provider, where it appears, plus a few clear risks and, if you ask, its license. It reads the code without running it, works offline by default, and has no dependencies.

**Status: 0.1 preview.** It is useful today for Python AI projects, and it misses some models (see [Accuracy](#accuracy)). Treat the output as a good first inventory, not a complete one.

## Install

Needs Python 3.11 or later.

```
pipx install aimanifest
```

or run it without installing:

```
uvx aimanifest scan .
```

## Usage

```
aimanifest scan path/to/project
aimanifest scan path/to/project --online                    # add Hugging Face licenses and versions
aimanifest scan path/to/project --format cyclonedx -o aibom.json
aimanifest scan path/to/project --fail-on high              # exit code 1 in CI
aimanifest scan path/to/project --min-confidence high       # leave out names that are only mentioned
aimanifest scan path/to/project --strict                    # exit code 1 if a file could not be read
aimanifest scan path/to/project --plain                     # a simple list instead of tables
aimanifest scan path/to/project --format sarif -o risks.sarif   # also: json, markdown
aimanifest scan path/to/project --write-baseline base.json  # accept today's risks ...
aimanifest scan path/to/project --baseline base.json --fail-on high   # ... and fail only on new ones
aimanifest diff old.json new.json --fail-on-new             # what changed between two CycloneDX reports
```

Example (from a small sample project, in a window 120 characters wide):

```
Scanned 1 file. Found 4 models, 0 weight files and 5 risks (3 high, 2 medium).

MODELS
┌────────────────────────────────────────┬─────────────┬──────────┬────────────┬──────┬───────────────┐
│ Model                                  │ Provider    │ Listed   │ Confidence │ Use  │ Found in      │
├────────────────────────────────────────┼─────────────┼──────────┼────────────┼──────┼───────────────┤
│ gpt-4                                  │ openai      │ official │ high       │ used │ app/chat.py:7 │
│ gpt-4o-mini                            │ openai      │ official │ high       │ used │ app/chat.py:6 │
│ sentence-transformers/all-MiniLM-L6-v2 │ huggingface │ -        │ high       │ used │ app/chat.py:8 │
│ someorg/custom-model                   │ huggingface │ -        │ high       │ used │ app/chat.py:9 │
└────────────────────────────────────────┴─────────────┴──────────┴────────────┴──────┴───────────────┘

RISKS
┌──────────┬──────────────────┬────────────────────────────────────────┬───────────────────────────────┬───────────────┐
│ Severity │ Rule             │ Model                                  │ What to do                    │ Found in      │
├──────────┼──────────────────┼────────────────────────────────────────┼───────────────────────────────┼───────────────┤
│ HIGH     │ deprecated-model │ gpt-4o-mini                            │ shuts down Jan 14, 2027 (27   │ app/chat.py:6 │
│          │                  │                                        │ days left); use gpt-6-luna    │               │
│ HIGH     │ remote-code      │ someorg/custom-model                   │ remove it if the model works  │ app/chat.py:9 │
│          │                  │                                        │ without it; otherwise review  │               │
│          │                  │                                        │ that code and pin             │               │
│          │                  │                                        │ revision=<commit SHA>         │               │
│ HIGH     │ retired-model    │ gpt-4                                  │ shut down Oct 23, 2026; use   │ app/chat.py:7 │
│          │                  │                                        │ gpt-5.6-sol                   │               │
│ MEDIUM   │ unpinned-model   │ sentence-transformers/all-MiniLM-L6-v2 │ pass revision=<full commit    │ app/chat.py:8 │
```

On a terminal you get boxed, colored tables. Piped or saved with `-o`, they are plain ASCII without color (`NO_COLOR` also turns color off), and `--plain` gives a simple list. `-v` adds every location and explains the columns. In a narrow window, columns are shortened or hidden, and the report says so.

In Windows PowerShell, save with `-o file` and not `>`: PowerShell 5 writes `>` files as UTF-16. `--online` keeps Hugging Face answers in a cache for 7 days (1 day for names not found; `AIMANIFEST_CACHE_DIR` moves it), and the report says how many names were sent.

Using it in CI, with a GitHub Action, is described in [CI](https://github.com/jagan-raj-r/aimanifest/blob/main/docs/CI.md). **Accepting a risk.** Three ways, all counted in the report so nothing is hidden: a comment `# aimanifest: ignore` (or `ignore[rule-name]`) on the line of the risk or the line above it; a baseline file of the risks you have today (`--write-baseline`, then `--baseline`); and a `.aimanifest.toml` file in the scanned folder (or `--waivers FILE`) with `[[waiver]]` entries, each needing a `rule` and a `reason`, and optionally a `model`, a `file` pattern and an `expires` date. A waiver stops applying on its expiry date, and the report names it.

The exit code is 0 on success and 1 when a risk at or above `--fail-on` is found. A crash never uses 1, so a CI job can tell it from a finding. All codes are in [Safety](https://github.com/jagan-raj-r/aimanifest/blob/main/docs/SAFETY.md).

## What it does

Most projects that use AI have no list of which models they depend on. The names are scattered through code, settings files and notebooks. When a provider shuts a model down, or a model on Hugging Face changes or has a restrictive license, nobody knows which projects are affected.

AI Manifest answers three questions about a folder of code:

1. **Which AI models does it use, and where?** Each model is listed once, with every file and line where it appears.
2. **Is any of it risky?** For example a model the provider has retired, a name with no fixed version, weights that can run code when loaded, or a missing license.
3. **Can I hand this to other tools?** The result can be saved as a CycloneDX 1.6 SBOM, a standard format that security and compliance tools already read.

## How it works

It reads your files as text and, for Python, as a syntax tree. It never imports or runs your code, so scanning an untrusted project is safe. Rules decide whether a string is a model name, by what it looks like (`gpt-4o`, `claude-opus-4-5`, `org/name`) and where it sits (a `model=` setting, a loader call, a download command). A name in a price table is shown as `referenced`, not as a model the code calls.

It then merges repeated names into one entry, rates how sure it is about each, and checks them against a saved list of known models and retirement dates. The list ships inside the package, so the scan sends nothing anywhere. The one optional network step is `--online`, which looks up a Hugging Face model's license and version.

It reads Python files, notebooks, YAML and shell scripts, and `.env`, TOML, JSON and Dockerfile settings (only values under model keys), and lists weight files by name and size without opening them. Details: [How it works](https://github.com/jagan-raj-r/aimanifest/blob/main/docs/HOW-IT-WORKS.md).

## Risks

It flags a hosted model the provider has retired or will retire, `trust_remote_code`, Hugging Face models with no pinned version, pickle-based weights, and (with `--online`) missing or restrictive licenses. Each warning says what to do. The full list of checks and the CycloneDX output are in [Risks](https://github.com/jagan-raj-r/aimanifest/blob/main/docs/RISKS.md).

## Accuracy

Measured on public repositories the tool had not seen, labelled by a separate AI agent that never saw the tool or its results. Each result is the first and only run on that repository.

| Repository | Models in key | Found | Reported correctly |
|---|---|---|---|
| `huggingface/smolagents` | 17 | 82% | 100% |
| `HKUDS/LightRAG` | 48 | 58% | 100% |
| `mem0ai/mem0` | 42 | 83% | 100% |
| `stanfordnlp/dspy` | 26 | 31% | 100% |
| `assafelovic/gpt-researcher` | 60 | 83% | 94% |
| `crewAIInc/crewAI-examples` | 10 | 80% | 100% |

- **Expect to miss some models**, most often unusual names and names chosen at run time. Recall ranged from 31% to 83%.
- The answer keys were made by an AI agent and **have not been checked by a person**.
- The tool was improved after each test, so these are not figures for the current version.

On the same repositories, cdxgen found 12–21% and ai-bom found 2–29%. More detail and caveats: [Accuracy](https://github.com/jagan-raj-r/aimanifest/blob/main/docs/ACCURACY.md).

## Privacy

A normal scan makes no network calls. Only `--online` does, and it sends model names only (including private ones in your code), never code or file paths. Scanned code is parsed, never run. More: [Safety](https://github.com/jagan-raj-r/aimanifest/blob/main/docs/SAFETY.md).

## Limits

- Names decided at run time are counted but not identified.
- Python, notebooks, YAML, shell scripts, `.env`, TOML, JSON and Dockerfiles are read fully. JavaScript and TypeScript get a lighter line-by-line read (model keys, provider calls, environment defaults, loaders, clear model names); names built at run time are missed. Not read yet: Java, C#, Go and Rust. The report says how many files in those languages were left out.
- Hosted open models, such as an open model served by Groq or Bedrock, get no license.
- Provider names are inferred from naming; hosted names are not confirmed to exist.

## Development

```
git clone https://github.com/jagan-raj-r/aimanifest.git
cd aimanifest
pip install -e ".[dev]"
python -m unittest discover -s tests
```

How accuracy is measured is in [TESTING.md](https://github.com/jagan-raj-r/aimanifest/blob/main/TESTING.md), and release steps are in [RELEASING.md](https://github.com/jagan-raj-r/aimanifest/blob/main/RELEASING.md).

## License

Apache-2.0. Copyright 2026 Jagan Raj Raviraja. See [LICENSE](https://github.com/jagan-raj-r/aimanifest/blob/main/LICENSE).
