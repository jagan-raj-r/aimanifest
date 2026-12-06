# AI Manifest

Know what AI is inside your code.

**Status: early development.** The current version lists models, a first set of risks and, with `--online`, Hugging Face licenses. It is not published to PyPI.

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

## Known model names

Detection works from where a string appears and what it looks like. A saved list of model names helps with names that follow no pattern, and the report says where each name is listed:

| `LISTED` | Meaning |
|---|---|
| `official` | In the provider's own SDK or documentation (OpenAI, Anthropic, Google, Voyage) |
| `community` | In [models.dev](https://models.dev) or [LiteLLM](https://github.com/BerriAI/litellm), not confirmed by the provider |
| `-` | On neither list. This does not mean the model is wrong or does not exist |

A list entry counts only where the code already suggests a model: a model setting, a variable such as `LLM_MODEL`, or a collection whose name contains `models`. Single plain words are never listed. The list is saved in the package, so nothing is sent anywhere; rebuild it with `python tools/update_models.py`. Sources and their licenses are in [THIRD_PARTY.md](THIRD_PARTY.md). Retirement warnings use official pages only.

## Risk checks

All checks except the license rules run offline. The license rules read only the license name, so restrictions inside a named license, such as the Llama licenses, are not flagged.

| Rule | Severity | What it flags |
|---|---|---|
| `remote-code` | high (medium when pinned to a commit) | `trust_remote_code` switched on in Python, notebooks, YAML or shell |
| `unpinned-model` | medium | A Hugging Face loader call without `revision=<full commit SHA>` |
| `pickle-weights` | medium | Weight files in pickle-based formats |
| `retired-model` | high | A hosted model the provider has shut down |
| `deprecated-model` | medium (high within 30 days) | A hosted model with an announced retirement |
| `redirected-model` | medium | A name the provider now answers with a different model |
| `floating-model` | medium | A hosted `-latest` name |
| `noncommercial-license` | medium | With `--online`: a declared license that restricts commercial use, such as `cc-by-nc-4.0` |
| `custom-license` | medium | With `--online`: the author's own terms, shown with a link. The tool does not read them |
| `no-license` | medium | With `--online`: a Hugging Face model with no declared license |

Add `--fail-on high` or `--fail-on medium` to exit with code 1 in CI.

Retirement dates come from the official OpenAI, Anthropic and Google Gemini API pages, saved in the package; the report shows the date of that list. Cloud platforms such as Azure, Bedrock and Vertex AI set their own dates. A model without a warning is not confirmed to be available, because older models can be missing from those pages. Rebuild the list with `python tools/update_retirements.py`.

A value decided at run time, such as `trust_remote_code=args.trust`, is not flagged. NeMo loaders are not asked for a revision because they do not take one. A local folder passed to a loader by a plain name can be mistaken for an unpinned model.

## Licenses and versions

```
aimanifest scan path/to/project --online
```

For `hf-style` names this adds the declared license, whether access is gated, the current commit SHA and the declared base model. A normal scan makes no network calls. With `--online`, the model names (including any private ones in your code) are sent to huggingface.co; code, file paths and tokens are not. No weights are downloaded. Answers are cached for 7 days (set `AIMANIFEST_CACHE_DIR` to move the cache), and a network failure leaves names marked `not checked`.

Licenses are what the model's author declared, not legal advice. The version shown is the current one, which is not necessarily what an unpinned load received earlier. Hosted models are not looked up, and gated or private models you could only see with a token show only what is public.

## What is scanned

Test files are skipped unless you pass `--include-tests`. The scanned code is parsed, never imported or run.

The provider column is inferred from naming. `hf-style` names are confirmed against Hugging Face only with `--online`.

Comments are not scanned. Notebook outputs are discarded while reading, so large notebooks are covered. An unfamiliar model name is reported, with provider `unknown`, only where a setting such as `MODEL_ID` or `model=` makes its meaning clear.

**Limits:** names decided at run time are counted but not identified. Only Python, notebooks, YAML and shell scripts are read.

## CycloneDX output

`--format cyclonedx -o aibom.json` writes CycloneDX 1.6 JSON, tested against the official schema. Models are `machine-learning-model` components with their locations; with `--online` they also carry the license, current version and base model. Risks are `aimanifest:risk` properties on the component they affect, or on the document when no model is known. They are not listed as vulnerabilities. Use `-o` rather than `>` in Windows PowerShell, which would change the file's encoding.

## Tests

```
pip install -e ".[dev]"
python -m unittest discover -s tests
```

Without the `dev` extra the schema tests are skipped.

## Planned usage, once published to PyPI

```
uvx aimanifest scan .
```

- [Plan](PLAN.md): scope, design, milestones and release steps
- [Benchmark](benchmark/README.md): how detection accuracy is measured

## License

Apache-2.0. See [LICENSE](LICENSE).
