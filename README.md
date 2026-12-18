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

## Use

```
aimanifest scan path/to/project
aimanifest scan path/to/project --online                    # add Hugging Face licenses and versions
aimanifest scan path/to/project --format cyclonedx -o aibom.json
aimanifest scan path/to/project --fail-on high              # exit code 1 in CI
aimanifest scan path/to/project --min-confidence high           # leave out names that are only mentioned
aimanifest scan path/to/project --strict                    # exit code 1 if a file could not be read
```

Example (from a five-line sample project):

```
MODEL                                   PROVIDER  LISTED    CONFIDENCE  USE   FOUND IN
gpt-4                                   openai    official  high        used  app/chat.py:7
gpt-4o-mini                             openai    official  high        used  app/chat.py:6
sentence-transformers/all-MiniLM-L6-v2  hf-style  -         high        used  app/chat.py:8
someorg/custom-model                    hf-style  -         high        used  app/chat.py:9

RISKS
  HIGH  deprecated-model (1): the provider has announced that this model is going away.
      app/chat.py:6  gpt-4o-mini: shuts down Jan 14, 2027 (27 days left); use gpt-6-luna
  HIGH  remote-code (1): trust_remote_code runs code from the model's repository on your machine.
      app/chat.py:9  someorg/custom-model
  HIGH  retired-model (1): the provider has shut this model down, so requests to it fail.
      app/chat.py:7  gpt-4: shut down Oct 23, 2026; use gpt-5.6-sol
  MEDIUM  unpinned-model (2): the model has no fixed version, so a later run can download different files.
      app/chat.py:8  sentence-transformers/all-MiniLM-L6-v2
      app/chat.py:9  someorg/custom-model
```

Exit codes: 0 success, 1 a risk at or above `--fail-on` was found (or, with `--strict`, a file or folder could not be read), 2 the tool could not do what was asked (bad path or file type, unwritable output, or an internal error), 130 interrupted. A crash never uses exit code 1, so a CI job can tell it from a finding. A file that cannot be read is skipped and listed in the report (and in CycloneDX output); one bad file never stops the scan. Because a skipped file can hide models and risks, `--strict` turns it into a failure.

## What it does

Most projects that use AI have no list of which models they depend on. The names are scattered through code, settings files and notebooks: `model="gpt-4o"` in one file, `from_pretrained("org/name")` in another, a model name in a YAML file. When a provider shuts a model down, or a model on Hugging Face changes or has a restrictive license, nobody knows which projects are affected.

AI Manifest answers three questions about a folder of code:

1. **Which AI models does it use, and where?** Each model is listed once, with every file and line where it appears.
2. **Is any of it risky?** For example a model the provider has retired, a name with no fixed version, weights that can run code when loaded, or a missing license.
3. **Can I hand this to other tools?** The result can be saved as a CycloneDX 1.6 SBOM, a standard format that security and compliance tools already read.

## How it works

It reads your files as text and, for Python, as a syntax tree. It never imports or runs your code, so scanning an untrusted project is safe. Rules decide whether a string is a model name. The rules look at what the string looks like (`gpt-4o`, `claude-opus-4-5`, `org/name`) and where it sits (a `model=` setting, a loader call, a download command). A name in a price table is reported as a mention, not as a model the code calls.

After reading, it merges repeated names into one entry, rates how sure it is about each, and checks the entries against a saved list of known models and retirement dates. That list ships inside the package, so the scan sends nothing anywhere. The one optional network step is `--online`, which looks up a Hugging Face model's license and version. Weight files are only listed by name and size, and are never opened.

## What it reads

| Source | What is reported |
|---|---|
| Python and notebooks | Variables set in an earlier notebook cell are followed, and `!` shell lines are scanned for downloads. Hugging Face style names and hosted models (OpenAI, Anthropic, Google, AWS Bedrock and others), including names held in variables, imported constants, environment-variable defaults and tables of models |
| YAML | Model settings such as `model: gpt-4o`, and Docker Compose defaults such as `${MODEL:-org/name}` |
| Shell scripts | Model downloads and obvious model settings |
| Weight files | Listed by name and size, never opened |

Test files are skipped unless you pass `--include-tests`. The scanned code is parsed, never imported or run. Comments are not scanned. Notebook outputs are discarded while reading, so large notebooks are covered.

**Not read yet:** `.env`, JSON and TOML files, Dockerfiles, JavaScript, TypeScript, Java, Go and other languages.

## How names are found

There is no AI in the scanner. Names are found by rules that look at where a string appears (a model setting, a loader call, a download) and what it looks like (`gpt-…`, `claude-…`, `organisation/name`).

A name that is clearly a hosted model (it follows a provider's own naming, such as `gpt-4.1`, `claude-opus-4-5`, `openai/gpt-4o` or `openai:gpt-4.1`) is listed wherever it appears in code strings, outside comments and docstrings. If the place does not show a call (a table of prices, a list of supported models, a router), it is only a mention and raises no retirement warning. Names that need more evidence (`organisation/name`, bare names) are listed only where the code clearly means a model: a model setting, a parameter default, a loader or a table. An unfamiliar name in a model setting must carry a signal, a `name:tag` (`mistral-nemo:latest`) or a digit with a separator (`llama3.1`, `all-MiniLM-L6-v2`); a plain word or a hyphenated word without a digit (`openhermes`, `arctic-embed`) could be a label and is missed. Tokenizer encodings such as `o200k_base`, family stems such as `gemini-3`, file names and run labels are never models.

A saved list of known model names helps with names that follow no pattern. The report shows where each name is listed:

| `LISTED` | Meaning |
|---|---|
| `official` | In the provider's own SDK or documentation (OpenAI, Anthropic, Google, Voyage) |
| `community` | In [models.dev](https://models.dev) or [LiteLLM](https://github.com/BerriAI/litellm), not confirmed by the provider |
| `-` | On neither list. This does not mean the name is wrong |

A list entry counts only where the code already suggests a model. The list is saved in the package, so nothing is sent anywhere. Sources and licenses are in [THIRD_PARTY.md](https://github.com/jagan-raj-r/aimanifest/blob/main/THIRD_PARTY.md).

## Confidence

Every model has a **use** and a **confidence**, so you can tell what the code does from what it merely names.

| Use | Meaning |
|---|---|
| `used` | The code loads, calls or configures it: a model setting, a loader, a call. Retirement checks apply. |
| `mention` | The name only appears: a table of prices, a list of supported models, a router, a prefix check. No retirement warning. |

| Confidence | Meaning |
|---|---|
| `high` | Used, and the place or the name's shape says it is a model |
| `medium` | Used but unfamiliar, or only mentioned and clearly a hosted or listed model |
| `low` | Only mentioned, and neither a provider's own naming nor on a known-model list |

`--min-confidence` leaves lower ones out of the list (the report says how many); risks are always kept. In CycloneDX they are `aimanifest:confidence` and `aimanifest:use`. On the 9 repositories used for development, 205 of 205 `high`-and-`used` names were in the answer keys, against 33 of 56 for `medium` mentions (most of the rest are names the keys call optional); treat `mention` entries as a list of names to look at, not as confirmed use.

## Risk checks

| Rule | Severity | What it flags |
|---|---|---|
| `remote-code` | high (medium when pinned to a commit) | `trust_remote_code` switched on in Python, notebooks, YAML or shell |
| `unpinned-model` | medium | A Hugging Face loader call without `revision=<full commit SHA>` |
| `pickle-weights` | medium | Weight files in pickle-based formats |
| `retired-model` | high | A hosted model the provider has shut down |
| `deprecated-model` | medium (high within 30 days) | A hosted model with an announced retirement |
| `redirected-model` | medium | A name the provider now answers with a different model |
| `floating-model` | medium | A hosted `-latest` name |
| `noncommercial-license` | medium | With `--online`: a license that restricts commercial use, such as `cc-by-nc-4.0` |
| `custom-license` | medium | With `--online`: the author's own terms, shown with a link. The tool does not read them |
| `no-license` | medium | With `--online`: a Hugging Face model with no declared license |

Retirement dates come from the official OpenAI, Anthropic and Google Gemini API pages, saved in the package; the report shows the date of that list. A model without a warning is not confirmed to be available, because older models can be missing from those pages. Cloud platforms such as Azure, Bedrock and Vertex AI set their own dates, so code using them can be warned wrongly. Rebuild the list with `python tools/update_retirements.py`.

A name that is only mentioned, such as in a table of supported models, a sample API response, a tokenizer setting or a tokenizer list, is reported as a model but raises no retirement warning. A model written once and used in many places is warned about once, where it is written. Ollama tags such as `llama3:latest` are not flagged as floating, because Ollama is a local runtime.

Not flagged: values decided at run time (`trust_remote_code=args.trust`); restrictions inside a named license, such as the Llama licenses. NeMo loaders are not asked for a revision because they do not take one. A local folder passed to a loader by a plain name can be mistaken for an unpinned model.

## Licenses and versions

```
aimanifest scan path/to/project --online
```

For `hf-style` names this adds the declared license, whether access is gated, the current commit SHA and the declared base model. With `--online`, **model names are sent to huggingface.co**, including private ones in your code; code, file paths and tokens are not. No weights are downloaded. Answers are cached for 7 days, and 1 day for names not found (set `AIMANIFEST_CACHE_DIR` to move the cache; without a usable folder nothing is cached). A network failure, a block or a rate limit leaves names marked `not checked` and is never remembered as "not found".

Licenses are what the model's author declared, not legal advice. The version shown is the current one, which is not necessarily what an unpinned load received earlier. Hosted models are not looked up.

## CycloneDX output

`--format cyclonedx -o aibom.json` writes CycloneDX 1.6 JSON, tested against the official schema. Models are `machine-learning-model` components with their locations; with `--online` they also carry the license, current version and base model. Risks are `aimanifest:risk` properties on the component they affect, or on the document when no model is known. They are not listed as vulnerabilities. Use `-o` rather than `>` in Windows PowerShell, which would change the file's encoding.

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

On the same repositories, cdxgen found 12–21% with 9–12% of its entries correct, and ai-bom found 2–29%.

Read these figures with care:

- **Recall varies a lot between repositories** (31% to 83% across the tests, including an earlier one). `dspy`, full of notebooks and a vendored library, is the lowest. After fixing what each test showed, those repositories score 88% to 100%, but they are no longer unseen, so those scores say nothing about new code. `crewAI-examples` has only 10 models, so one miss is 10 points. Expect to miss some models, most often unusual names and names chosen at run time.
- The answer keys were made by an AI agent and **have not been checked by a person**.
- The tool was improved after each test, so these are not figures for the current version; later repositories are the better guide.
- In a check of 23 risk warnings on `mem0`, 18 were correct and 5 were wrong. The cause (names in a classification set) was fixed afterwards, and the fix has not been tested on a new repository.

The benchmark and keys are in [`benchmark/`](https://github.com/jagan-raj-r/aimanifest/tree/main/benchmark).

## Privacy and safety

- A normal scan makes no network calls. Only `--online` does, and it sends model names only.
- Scanned code is parsed, never imported or executed. Symbolic links and Windows junctions are not followed, and are listed as skipped; devices and pipes are never opened. Folders skipped by name (such as `node_modules`, `.venv`, `build`, `dist`, `.github`) are listed at the end of the report. A Python file over 2 MB, or another file over 5 MB, is skipped and listed in the report (notebook outputs are dropped before the limit is applied).
- Terminal output strips control characters from scanned text.

## Limits

- Names decided at run time are counted but not identified.
- Only Python, notebooks, YAML and shell scripts are read.
- Hosted open models, such as an open model served by Groq or Bedrock, get no license.
- Provider names are inferred from naming; hosted names are not confirmed to exist.

## Development

```
git clone https://github.com/jagan-raj-r/aimanifest.git
cd aimanifest
pip install -e ".[dev]"
python -m unittest discover -s tests
```

Without the `dev` extra the CycloneDX schema tests are skipped. How accuracy is measured, and how to repeat each kind of test, is in [TESTING.md](https://github.com/jagan-raj-r/aimanifest/blob/main/TESTING.md). See [PLAN.md](https://github.com/jagan-raj-r/aimanifest/blob/main/PLAN.md) for the roadmap and [RELEASING.md](https://github.com/jagan-raj-r/aimanifest/blob/main/RELEASING.md) for release steps.

## License

Apache-2.0. See [LICENSE](https://github.com/jagan-raj-r/aimanifest/blob/main/LICENSE).
