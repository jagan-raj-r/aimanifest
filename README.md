# AI Manifest

Know what AI is inside your code.

**Status: early development.** The current version finds Hugging Face style model IDs only. It is not yet published to PyPI.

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

It reads `.py`, `.ipynb` and `.yaml` files, skips test files unless you pass `--include-tests`, and never imports or runs the scanned code.

**Not yet covered:** hosted models such as `gpt-4o`, weight files, shell scripts, licenses and risk checks.

Run the tests with `python -m unittest discover -s tests`.

## Planned usage, once published to PyPI

```
uvx aimanifest scan .
```

- [Plan](PLAN.md): scope, design, milestones and release steps
- [Benchmark](benchmark/README.md): how detection accuracy is measured

## License

Apache-2.0. See [LICENSE](LICENSE).
