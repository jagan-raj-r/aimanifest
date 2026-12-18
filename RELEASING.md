# Releasing

A version uploaded to PyPI can never be replaced or reused, so check everything on TestPyPI first.

## Once, before the first release

1. Make the GitHub repository public. The package page links to it, and the README links point at it.
2. Create accounts on [PyPI](https://pypi.org) and [TestPyPI](https://test.pypi.org), both with two-factor sign-in.
3. Create an API token on each. Keep it out of the repository and out of shell history.
4. Decide whether to use [trusted publishing](https://docs.pypi.org/trusted-publishers/) from GitHub Actions
   instead of tokens (recommended once the repository is public).

## Every release

1. Refresh the data and review the difference (already done for 0.1.0, repeat for later releases):
   ```
   python tools/update_retirements.py
   python tools/update_models.py
   git diff --stat src/aimanifest
   ```
2. Update `version` in `pyproject.toml` and `__version__` in `src/aimanifest/__init__.py` (a test checks they match),
   and add the changes to `CHANGELOG.md`.
3. Run the tests with the validator installed: `pip install -e ".[dev]"` then `python -m unittest discover -s tests`.
4. Build and check:
   ```
   pip install build twine
   python -m build
   python -m twine check dist/*
   ```
5. Test in a clean environment, away from the source folder:
   ```
   python -m venv /tmp/check && /tmp/check/bin/pip install dist/aimanifest-<version>-py3-none-any.whl
   /tmp/check/bin/aimanifest --version
   /tmp/check/bin/aimanifest scan <some project>
   ```
   On Windows the commands are in `Scripts` instead of `bin`, for example `check\Scripts\aimanifest --version`.
6. Upload to TestPyPI, then install from it:
   ```
   python -m twine upload --repository testpypi dist/*
   pip install --index-url https://test.pypi.org/simple/ aimanifest
   ```
7. When that works, upload to PyPI: `python -m twine upload dist/*`.
8. Tag the release in git and write release notes: `git tag v<version>`, then the maintainer pushes it with
   `git push origin v<version>`.
9. Check `uvx aimanifest scan .` and `pipx install aimanifest` from a clean machine or container.

## Keep the data fresh

The retirement dates and model names are snapshots. Rebuild them before each release, and consider a scheduled
job that opens a pull request with the difference. The report warns when the retirement list is over 90 days old.
