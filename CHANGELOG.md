# Changelog

## Unreleased

- Amazon Bedrock end-of-life dates (65 model IDs) from AWS's own list, also for IDs with a Region prefix (`us.`, `eu.`).
  The earliest Region's date is used and the warning says so. `update_retirements.py --only bedrock` refreshes one provider.
- New output formats: `--format sarif` (GitHub code scanning), `json` (for scripts) and `markdown` (a shareable report
  with the risks, what was not read, and where an AI inventory can help as evidence for the EU AI Act, NIST AI RMF,
  SOC 2 and ISO/IEC 42001).
- CycloneDX: risks are now also written as `vulnerabilities` (rule as id, severity, advice, the component or project
  affected), the report names the scanned project and its git commit, lists dependencies, and gives Hugging Face models a
  `pkg:huggingface` purl.
- A GitHub Action (`action.yml`) and a CI guide (`docs/CI.md`).
- Accept risks on purpose: `# aimanifest: ignore[rule]` comments, `--write-baseline` / `--baseline`, and waivers in
  `.aimanifest.toml` (rule, reason, optional model, file pattern and expiry). Suppressed risks are counted in the report.
- New command `aimanifest diff old.json new.json [--fail-on-new]` compares two CycloneDX reports.
- Reads JavaScript and TypeScript (`.js .jsx .mjs .cjs .ts .tsx .mts`) line by line: model keys, provider calls such
  as `openai("gpt-4o")`, `process.env.X || "name"` defaults, Hugging Face loaders, and clear hosted names as
  mentions. Declaration files, minified files and `*.test.*` / `*.spec.*` files are skipped.
- Reads `model_type`, `base_model`, `pretrained_model` and `backbone` in settings files as mentions, and treats
  JSON in a `config`, `configs` or `settings` folder as settings.
- New risk `unsafe-load`: `torch.load` without `weights_only=True` and `numpy.load(allow_pickle=True)`.
- New risk `unverified-download`: weight files downloaded with `wget`, `curl`, `load_state_dict_from_url` or
  `urlretrieve` where nothing checks a hash.
- The summary counts risks by table row, and says how many places they cover ("2 risks in 6 places").
- Warns when code in languages it does not read (TypeScript, JavaScript, Java, C#, Go, Rust, ...) was left out, and
  says so loudly when that is most of the code.
- `--strict` and `--fail-on` now fail when no file was read at all, and print the reason for every exit code 1.
- Reads `.env` files, TOML, JSON and Dockerfiles, only values under model keys. JSON that is not a settings file is
  referenced, not used. Lock files, `package.json`, minified JSON and JSON over 1 MB are skipped.
- The model list now includes Ollama's library (`llama3`, `mistral`, `phi3`, `openhermes`, ...) with provider
  `ollama`, and `llama3.1:8b` matches `llama3.1`. A bare Ollama word counts under a model setting, not in a list.
- Finds a model name given as the first argument of a `complete` or `embed` call, and a plain pretrained name
  (`bert-base-uncased`) under a `checkpoint` setting.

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
