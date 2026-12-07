# AI Manifest: build and release plan

**Tagline:** Know what AI is inside your code.
**Status:** M2 done. Offline risk checks, hosted-model retirement checks and license lookup (opt-in with `--online`, standard library only) are built. Before the 0.1 preview: validate the CycloneDX output, test on an unseen repository, publish to PyPI. Mapping hosted open models to their originals comes after 0.1. Human review of the answer keys is still open.

## 1. Goal

An open-source CLI that lists the AI models in a codebase, with where each is used, its license, whether it is pinned, and a few clear risks.

```
uvx aimanifest scan .
```

No config, account or API key required.

## 2. Principles

1. Precision first. If unsure, report "unresolved" instead of guessing.
2. One entry per model, with all its locations.
3. Never import, execute or unpickle anything from the scanned project.
4. Standard output, so it fits existing SBOM/SCA tools.
5. Publish measured accuracy and known limits.

## 3. v0.1 scope

| Area | Included |
|---|---|
| Detect | Hugging Face model IDs and hosted model names (Python, notebooks, YAML), model downloads in shell scripts, local weight files |
| Enrich | License, commit SHA and base model from Hugging Face; weights are never downloaded |
| Check | Unpinned revision or model alias; missing or restricted license; pickle-based weights; `trust_remote_code=True` |
| Output | Terminal table, CycloneDX 1.6 JSON |
| CI | Exit codes: 0 pass, 1 findings above threshold, 2 tool error |

**Out of scope:** package SBOMs, library CVEs, MCP, agents, datasets, other languages, HTML, SPDX, plugin API.

## 4. Design

```
scan files -> detect -> merge duplicates -> enrich -> check -> output
```

```
aimanifest/
  src/aimanifest/
    cli.py
    core/        file walking, data model
    detectors/   models.py
    enrich/      huggingface.py
    checks/
    output/      terminal.py, cyclonedx.py
  tests/fixtures/
  benchmark/     labelled answer keys and scoring script
```

**Data model**
- `Component`: kind, provider, id, revision, license, status (pinned / unpinned / alias / unresolved), evidence[]
- `Evidence`: file, line, rule id, how found (literal / inferred)
- `Finding`: rule id, severity, component, evidence, suggested fix

**Technical choices**
- Python 3.11+.
- Standard-library `ast` for Python and notebook cells. Revisit ast-grep or tree-sitter when adding other languages.
- Dependencies: `huggingface_hub`, `cyclonedx-python-lib`, `pyyaml`. No torch or transformers.
- Standalone, so users do not need Node or cdxgen.
- Safety limits: file size cap, no symlinks out of the project root.

## 5. Quality gate

Label the models in `ml-fastvlm`, part of `llama-cookbook` and part of `semantic-kernel` by hand **before** writing detectors. Keep one further repo unseen until release, to check we have not tuned to the test set.

Targets for v0.1 (proposed, adjust after the first labelling):

| Measure | Target |
|---|---|
| Precision | at least 90% |
| Recall on literal references | at least 80% |
| License filled for public Hugging Face models | at least 90% where the model card declares one |
| Compared with cdxgen on the same key | better precision and recall |
| Scan time on these repos | under 30 seconds, offline |

## 6. Milestones

Estimates assume one person working part time with AI help. They are rough.

| # | Milestone | Done when | Estimate |
|---|---|---|---|
| M0 | Answer keys and scoring script | cdxgen is scored against them | 2-3 days |
| M1 | Skeleton and Hugging Face detector | `scan` prints models with file and line | 3-4 days |
| M2 | Hosted models, weight files, merging | recall and precision measured | 3-4 days |
| M3 | Enrichment and cache | license and SHA shown; `--offline` works | 2-3 days |
| M4 | Checks and CycloneDX output | output passes schema validation | 3-4 days |
| M5 | Release prep | targets met, docs written | 2-3 days |

**Stop or change course:** if after M2 we are not clearly better than cdxgen, contribute upstream instead.

## 7. Release plan

**Before going public**
- [ ] Confirm the name on PyPI, GitHub, domains and trademarks
- [ ] Apache-2.0 `LICENSE`
- [ ] `README.md` with quick start, sample output, accuracy and limits
- [ ] `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`
- [ ] Tests in GitHub Actions on Windows, Linux and macOS
- [ ] Check that no scan results, secrets or cloned repos are committed

**Publishing**
1. GitHub repository, private until M5.
2. TestPyPI trial install.
3. PyPI release using Trusted Publishing (no long-lived token).
4. Tag `v0.1.0` with release notes.

**After release**
- Ask 5-10 developers or AppSec people to try it and report wrong or missed models.
- Share in relevant communities (for example OWASP and CycloneDX).

### Installing

Distributed through PyPI. Users do not need to clone the repository.

| Method | Command | Needs |
|---|---|---|
| Run without installing (recommended) | `uvx aimanifest scan .` | uv |
| Install as a command | `pipx install aimanifest` or `uv tool install aimanifest` | pipx or uv |
| Plain pip | `pip install aimanifest` | Python 3.11+ |

M5 checks all three on Windows, Linux and macOS. A GitHub Action and Docker image come in v0.2. Standalone binaries and an npm wrapper only if users ask.

## 8. Roadmap

| Version | Adds |
|---|---|
| v0.1 | Models |
| v0.2 | SARIF, waivers with expiry, GitHub Action, Docker image |
| v0.3 | MCP configs |
| v0.4 | Agents and datasets |

## 9. Risks

| Risk | Response |
|---|---|
| Model names built at runtime | Report as unresolved; document the limit |
| Existing tools improve | Re-test cdxgen and ai-bom before release |
| License data missing or wrong | Show the source; never present it as legal advice |
| Private model names sent to Hugging Face | See open decision 1 |
| Maintainer time | Keep v0.1 narrow |

## 10. Open decisions

1. Should online lookup be on by default (easier) or opt-in with `--online` (more private)?
2. GitHub under a personal account or a new organisation?
