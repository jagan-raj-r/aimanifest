# Changelog

## 0.1.1 (preview)

- Model and retirement data refreshed on 2026-12-24.
- New report layout: a summary line with the risks counted by level, a models table and a risks table with
  box lines and color on a terminal, plain ASCII tables when piped or saved with `-o`. Columns are shortened or
  hidden in a narrow window and the report says so. `--plain` keeps the simple list; `-v` adds a key to the columns.
- `huggingface` is shown instead of `hf-style`, and `referenced` instead of `mention`, on screen (CycloneDX keeps the stored values).
- One data file, `models.json`, with a schema, replaces the two earlier lists (no change in results).
- A shell `huggingface-cli download org/name` or `hf download` without `--revision` is now an unpinned-model risk,
  in scripts and in notebook cells.
- `google/gemini-*` names are the Gemini API, not Hugging Face (so retirement dates apply to them).
- Clearer messages: "Scanned 1 file", "Scanned 0 of 1 files" when a file could not be read, "unsupported
  encoding (UTF-16)" for UTF-16 and UTF-32 files, and a plain sentence when `-o` cannot write the file.
- `--online` says how many names were sent to huggingface.co and how many came from the cache.
- Help text for `path` and for the report columns.

## 0.1.0 (preview)

First release.

- Finds AI models in Python, notebooks, YAML and shell scripts, with provider and location.
- Lists model weight files without opening them.
- Offline risk checks: `trust_remote_code`, unpinned Hugging Face models, pickle-based weights, retired,
  deprecated, redirected and floating hosted models.
- `--online`: Hugging Face license, current version, gating and base model, with license warnings.
- Saved list of known model names, in two levels (official and community).
- CycloneDX 1.6 output, tested against the official schema.
- Every model has a use (`used` or `mention`) and a confidence (`high`, `medium`, `low`); `--min-confidence` filters the list.
- `--fail-on` for CI, and `--strict` to fail when a file or folder could not be read.
- Built for untrusted repositories: one bad file never stops a scan, a crash never uses exit code 1, links and
  junctions are not followed, large and hostile inputs are bounded in time and memory, and everything skipped
  is listed in the report and in the CycloneDX output.
