# Risk checks, licenses and CycloneDX output

For a short overview, see the [README](../README.md).

## Risk checks

| Rule | Severity | What it flags |
|---|---|---|
| `remote-code` | high (medium when pinned to a commit) | `trust_remote_code` switched on in Python, notebooks, YAML or shell |
| `unpinned-model` | medium | A Hugging Face loader call without `revision=<full commit SHA>`, or a shell `huggingface-cli download` / `hf download` without `--revision` |
| `pickle-weights` | medium | Weight files in pickle-based formats |
| `unsafe-load` | medium (high with `weights_only=False`) | `torch.load(...)` without `weights_only=True`, or `numpy.load(..., allow_pickle=True)`. A call with `**kwargs` is left alone. Plain `pickle.load` is not flagged: it is too common in code that has nothing to do with models |
| `unverified-download` | medium | `wget` or `curl` of a weight file (or a model archive) in a shell script, notebook or Dockerfile that never checks a hash, and `load_state_dict_from_url` without `check_hash=True`, or `urlretrieve` of a weight URL, in a file that does not import `hashlib`. A hash check anywhere in the script clears every download in it |
| `retired-model` | high | A hosted model the provider has shut down |
| `deprecated-model` | medium (high within 30 days) | A hosted model with an announced retirement |
| `redirected-model` | medium | A name the provider now answers with a different model |
| `floating-model` | medium | A hosted `-latest` name |
| `noncommercial-license` | medium | With `--online`: a license that restricts commercial use, such as `cc-by-nc-4.0` |
| `custom-license` | medium | With `--online`: the author's own terms, shown with a link. The tool does not read them |
| `no-license` | medium | With `--online`: a Hugging Face model with no declared license |

Retirement dates come from the official OpenAI, Anthropic and Google Gemini API pages, saved in the package; the report shows the date of that list. A model without a warning is not confirmed to be available, because older models can be missing from those pages. Amazon Bedrock model IDs (`anthropic.claude-3-haiku-20240307-v1:0`, also with a Region prefix such as `us.`) use Bedrock's own end-of-life list. Bedrock sets dates per Region and the data file holds one date per model, so the earliest is used and the warning says so. Azure and Vertex AI are not covered: they serve models under the same names as OpenAI and Google, and the tool cannot tell from the name which platform the code calls, so their dates could be wrong for it. Rebuild the whole list with `python tools/update_retirements.py`, or one provider with `--only bedrock`.

A name that is only mentioned, such as in a table of supported models, a sample API response, a tokenizer setting or a tokenizer list, is reported as a model but raises no retirement warning. A model written once and used in many places is warned about once, where it is written. Ollama tags such as `llama3:latest` are not flagged as floating, because Ollama is a local runtime.

Not flagged: values decided at run time (`trust_remote_code=args.trust`); restrictions inside a named license, such as the Llama licenses. NeMo loaders are not asked for a revision because they do not take one. A local folder passed to a loader by a plain name can be mistaken for an unpinned model.

## Licenses and versions

```
aimanifest scan path/to/project --online
```

For `hf-style` names this adds the declared license, whether access is gated, the current commit SHA and the declared base model. With `--online`, **model names are sent to huggingface.co**, including private ones in your code; code, file paths and tokens are not. No weights are downloaded. Answers are cached for 7 days, and 1 day for names not found (set `AIMANIFEST_CACHE_DIR` to move the cache; without a usable folder nothing is cached). A network failure, a block or a rate limit leaves names marked `not checked` and is never remembered as "not found".

Licenses are what the model's author declared, not legal advice. The version shown is the current one, which is not necessarily what an unpinned load received earlier. Hosted models are not looked up.

## CycloneDX output

`--format cyclonedx -o aibom.json` writes CycloneDX 1.6 JSON, tested against the official schema. Models are `machine-learning-model` components with their locations; with `--online` they also carry the license, current version and base model. The report names the scanned project (`metadata.component`, with its git commit when the folder is a git checkout) and lists the models it depends on. Hugging Face models carry a `pkg:huggingface/org/name` package URL. Risks are written twice: as `aimanifest:risk` properties on the component they affect (or on the document when no model is known), and as `vulnerabilities` entries with the rule as the id, `aimanifest` as the source, a severity, the advice and the component they affect. They are usage risks, not CVEs. Licenses come only from `--online`: the tool ships no license data, so an offline report has none.

`--format sarif` writes SARIF 2.1.0 for GitHub code scanning, `--format json` a plain JSON report for scripts, and `--format markdown` a report to share. Use `-o` rather than `>` in Windows PowerShell, which would change the file's encoding.
