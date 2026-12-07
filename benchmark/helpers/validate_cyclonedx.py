"""Validates every JSON file in a folder against the official CycloneDX 1.6 schema, strictly.

Usage: python validate_cyclonedx.py <folder>
Needs the validator: pip install -e ".[dev]"
"""
import pathlib
import sys

try:
    from cyclonedx.schema import SchemaVersion
    from cyclonedx.validation.json import JsonStrictValidator
except ImportError:
    sys.exit('The validator is not installed: pip install -e ".[dev]"')


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    validator = JsonStrictValidator(SchemaVersion.V1_6)
    good = bad = 0
    for path in sorted(pathlib.Path(sys.argv[1]).glob("*.json")):
        error = validator.validate_str(path.read_text(encoding="utf-8"))
        if error is None:
            good += 1
        else:
            bad += 1
            print("INVALID", path.stem, str(error)[:600])
    print(f"{good} valid, {bad} invalid")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
