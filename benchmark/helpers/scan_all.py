"""Scans every repository folder in a directory and writes one CycloneDX file per repository.

Usage: python scan_all.py <folder of repositories> <output folder> [--online]

Run it twice, once with the old code and once with the new, then compare with compare_runs.py.
To run the old code, extract it from git and point PYTHONPATH at it:
    git archive HEAD src | tar -x -C <somewhere>      then   PYTHONPATH=<somewhere>/src python scan_all.py ...
"""
import pathlib
import subprocess
import sys


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.exit(__doc__)
    repos, out = pathlib.Path(args[0]), pathlib.Path(args[1])
    out.mkdir(parents=True, exist_ok=True)
    extra = ["--online"] if "--online" in sys.argv else []
    for repo in sorted(p for p in repos.iterdir() if p.is_dir() and "__" in p.name):
        target = out / f"{repo.name}.json"
        done = subprocess.run([sys.executable, "-m", "aimanifest", "scan", str(repo), "--format", "cyclonedx",
                               "-o", str(target), *extra], capture_output=True, text=True)
        print(f"{repo.name}: {'ok' if done.returncode == 0 else 'FAILED ' + done.stderr.strip()[-200:]}")


if __name__ == "__main__":
    main()
