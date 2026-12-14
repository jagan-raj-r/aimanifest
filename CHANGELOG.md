# Changelog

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
