# How AI Manifest finds models

This page explains what the scanner reads, how it decides that a string is a model name, and what the `LISTED`, `USE` and `CONFIDENCE` columns mean. For a short overview, see the [README](../README.md).

## What it reads

| Source | What is reported |
|---|---|
| Python and notebooks | Variables set in an earlier notebook cell are followed, and `!` shell lines are scanned for downloads. Hugging Face style names and hosted models (OpenAI, Anthropic, Google, AWS Bedrock and others), including names held in variables, imported constants, environment-variable defaults and tables of models |
| YAML | Model settings such as `model: gpt-4o`, and Docker Compose defaults such as `${MODEL:-org/name}` |
| Shell scripts | Model downloads and obvious model settings |
| `.env`, TOML, JSON | Only a value under a key that names a model (`LLM_MODEL`, `model`, `ModelId`, `deploymentName`), never the rest of the text. JSON counts as used only in settings files (`*settings*`, `*config*`); other JSON, such as a recorded response, is referenced. Lock files, `package.json`, `tsconfig`, minified JSON and JSON over 1 MB are skipped |
| Dockerfiles | `ENV` and `ARG` settings, and `RUN` lines read like a shell script (downloads, `huggingface-cli download` without a revision) |
| JavaScript, TypeScript | A light line-by-line read, no parsing: a model key (`model: "gpt-4o"`), a provider call (`openai("gpt-4o")`), `process.env.X \|\| "name"`, a Hugging Face `pipeline`/`from_pretrained`, and clear hosted names as mentions. Variables are not followed. Declaration, minified and `*.test.*` / `*.spec.*` files are skipped |
| Weight files | Listed by name and size, never opened |

Test files are skipped unless you pass `--include-tests`. The scanned code is parsed, never imported or run. Comments are not scanned. Notebook outputs are discarded while reading, so large notebooks are covered.

**Not read yet:** Java, C#, Go, Rust and other languages. The report counts those files, so the gap is never silent.

## How names are found

There is no AI in the scanner. Names are found by rules that look at where a string appears (a model setting, a loader call, a download) and what it looks like (`gpt-…`, `claude-…`, `organisation/name`).

A name that is clearly a hosted model (it follows a provider's own naming, such as `gpt-4.1`, `claude-opus-4-5`, `openai/gpt-4o` or `openai:gpt-4.1`) is listed wherever it appears in code strings, outside comments and docstrings. If the place does not show a call (a table of prices, a list of supported models, a router), it is only a mention and raises no retirement warning.

Names that need more evidence (`organisation/name`, bare names) are listed only where the code clearly means a model: a model setting, a parameter default, a loader or a table. An unfamiliar name in a model setting must carry a signal, a `name:tag` (`mistral-nemo:latest`) or a digit with a separator (`llama3.1`, `all-MiniLM-L6-v2`). A plain word or a hyphenated word without a digit (`openhermes`, `arctic-embed`) could be a label and is missed.

Tokenizer encodings such as `o200k_base`, family stems such as `gemini-3`, file names and run labels are never models.

## The known-model list

A saved list of known model names helps with names that follow no pattern. The report shows where each name is listed:

| `LISTED` | Meaning |
|---|---|
| `official` | In the provider's own SDK or documentation (OpenAI, Anthropic, Google, Voyage) |
| `community` | In [models.dev](https://models.dev) or [LiteLLM](https://github.com/BerriAI/litellm), not confirmed by the provider |
| `-` | On neither list. This does not mean the name is wrong |

A list entry counts only where the code already suggests a model. The list is saved in the package, so nothing is sent anywhere. Sources and licenses are in [THIRD_PARTY.md](../THIRD_PARTY.md).

## Use and confidence

Every model has a **use** and a **confidence**, so you can tell what the code does from what it merely names.

| Use | Meaning |
|---|---|
| `used` | The code loads, calls or configures it: a model setting, a loader, a call. Retirement checks apply. |
| `mention` (shown as `referenced` on screen) | The name only appears: a table of prices, a list of supported models, a router, a prefix check. No retirement warning. |

| Confidence | Meaning |
|---|---|
| `high` | Used, and the place or the name's shape says it is a model |
| `medium` | Used but unfamiliar, or only mentioned and clearly a hosted or listed model |
| `low` | Only mentioned, and neither a provider's own naming nor on a known-model list |

`--min-confidence` leaves lower ones out of the list (the report says how many); risks are always kept. In CycloneDX they are `aimanifest:confidence` and `aimanifest:use`. On the 9 repositories used for development, 205 of 205 `high`-and-`used` names were in the answer keys, against 33 of 56 for `medium` mentions (most of the rest are names the keys call optional); treat `mention` entries as a list of names to look at, not as confirmed use.
