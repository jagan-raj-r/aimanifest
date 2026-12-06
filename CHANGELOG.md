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
- `--fail-on` for CI.
