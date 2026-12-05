# AI Manifest

Know what AI is inside your code.

**Status: early development.** The current version lists models. It does not report licenses or risks yet, and is not published to PyPI.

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

## What it finds

| Source | What is reported |
|---|---|
| Python and notebooks | Hugging Face style names and hosted models (OpenAI, Anthropic, Google, AWS Bedrock and others), including names held in variables or imported constants |
| YAML | Model settings such as `model: gpt-4o` |
| Shell scripts | Model downloads and obvious model settings |
| Weight files | Listed by name and size, never opened |

Test files are skipped unless you pass `--include-tests`. The scanned code is parsed, never imported or run.

The provider column is inferred from naming. `hf-style` names are not yet confirmed against any registry.

Comments are not scanned. Notebook outputs are discarded while reading, so large notebooks are covered. An unfamiliar model name is reported, with provider `unknown`, only where a setting such as `MODEL_ID` or `model=` makes its meaning clear.

**Limits:** names decided at run time are counted but not identified. Only Python, notebooks, YAML and shell scripts are read.

Run the tests with `python -m unittest discover -s tests`.

## Planned usage, once published to PyPI

```
uvx aimanifest scan .
```

- [Plan](PLAN.md): scope, design, milestones and release steps
- [Benchmark](benchmark/README.md): how detection accuracy is measured

## License

Apache-2.0. See [LICENSE](LICENSE).
