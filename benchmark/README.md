# Benchmark

Hand-labelled answer keys for measuring model detection.

```
python build_keys.py "../../Test"
python run.py "../../Test" <output folder>     # scan with aimanifest and score
python score.py "../../Test/results" -v
python pooled.py "../../Test" <output folder> --baseline baseline.json   # all keyed repositories together
python score.py "../../Test/results/trusera" --format ai-bom -v
```

## Labelling rules

- **Required:** a specific model identifier that code, a notebook code cell, config or script loads, calls, downloads, defaults to or lists as supported.
- **Optional** (neither rewarded nor penalised): local path placeholders, weight file names the code writes or looks for, architecture names, dummy entries.
- **Not a model:** variables, class names, SDKs, frameworks, providers, datasets, comments, docstrings and markdown.
- **Not scored yet:** models chosen at runtime (command-line arguments, environment variables).
- The same model under a short and a full name counts once.
- `v01: false` marks models only reachable through shell scripts, which v0.1 does not plan to read.

## Scoring

Per repository, by unique model. Only claims located in the key's scope and in .py, .ipynb, .yaml, .sh or .json files count.
Matching ignores case. A right name counts only if the tool places it in a file that contains it. Hugging Face style IDs also match without the organisation. For ai-bom, only entries that name a specific model are scored; its SDK and import entries are reported separately.
Locations are recorded in the keys but not scored yet.

## Limits

- Labelled by an AI assistant and audited by a second AI pass, which found no missed models. **Not yet checked by a person.**
- Candidates came from a broad filter over string literals without spaces, so a model could have been overlooked.
- Small sample: three repositories, partly sampled.
- Location lists come from text matching on code; comments, docstrings and markdown cells are skipped.
- `keys-holdout/` holds keys for repositories labelled by an agent that had not seen the code. Once misses from one have been studied, it measures progress only, and a new unseen repository is needed.
- Models listed only in comments (for example notebook `# @param` dropdowns) are optional.
