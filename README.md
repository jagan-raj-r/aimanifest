# AI Manifest

Know what AI is inside your code.

**Status: early development.** The current version lists models and a first set of risks. It does not report licenses yet, and is not published to PyPI.

AI Manifest will be an open-source CLI that lists the AI models in a codebase: where each is used, its license, whether it is pinned, and a few clear risks.

## Run from source

Needs Python 3.11 or later.

```
git clone https://github.com/jagan-raj-r/aimanifest.git
cd aimanifest
pip install -e .
aimanifest scan path/to/project
aimanifest scan path/to/project --format cyclonedx -o aibom.json
```

## What it finds

| Source | What is reported |
|---|---|
| Python and notebooks | Hugging Face style names and hosted models (OpenAI, Anthropic, Google, AWS Bedrock and others), including names held in variables or imported constants |
| YAML | Model settings such as `model: gpt-4o` |
| Shell scripts | Model downloads and obvious model settings |
| Weight files | Listed by name and size, never opened |

## Risk checks

All checks run offline.

| Rule | Severity | What it flags |
|---|---|---|
| `remote-code` | high (medium when pinned to a commit) | `trust_remote_code` switched on in Python, notebooks, YAML or shell |
| `unpinned-model` | medium | A Hugging Face loader call without `revision=<full commit SHA>` |
| `pickle-weights` | medium | Weight files in pickle-based formats |
| `retired-model` | high | A hosted model the provider has shut down |
| `deprecated-model` | medium (high within 30 days) | A hosted model with an announced retirement |
| `redirected-model` | medium | A name the provider now answers with a different model |
| `floating-model` | medium | A hosted `-latest` name |

Add `--fail-on high` or `--fail-on medium` to exit with code 1 in CI.

Retirement dates come from the official OpenAI, Anthropic and Google Gemini API pages, saved in the package; the report shows the date of that list. Cloud platforms such as Azure, Bedrock and Vertex AI set their own dates. A model without a warning is not confirmed to be available, because older models can be missing from those pages. Rebuild the list with `python tools/update_retirements.py`.

A value decided at run time, such as `trust_remote_code=args.trust`, is not flagged. NeMo loaders are not asked for a revision because they do not take one. A local folder passed to a loader by a plain name can be mistaken for an unpinned model.

## What is scanned

Test files are skipped unless you pass `--include-tests`. The scanned code is parsed, never imported or run.

The provider column is inferred from naming. `hf-style` names are not yet confirmed against any registry.

Comments are not scanned. Notebook outputs are discarded while reading, so large notebooks are covered. An unfamiliar model name is reported, with provider `unknown`, only where a setting such as `MODEL_ID` or `model=` makes its meaning clear.

**Limits:** names decided at run time are counted but not identified. Only Python, notebooks, YAML and shell scripts are read.

Run the tests with `python -m unittest discover -s tests`.

## Planned usage, once published to PyPI

```
uvx aimanifest scan .
```

- [Plan](PLAN.md): scope, design, milestones and release steps
- [Benchmark](benchmark/README.md): how detection accuracy is measured

## License

Apache-2.0. See [LICENSE](LICENSE).
