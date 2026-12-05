"""Scans the benchmark repositories with aimanifest and scores the result.
Usage: python run.py <folder holding the cloned repos> <output folder>"""
import json, pathlib, subprocess, sys

HERE = pathlib.Path(__file__).parent
repos, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
for kp in sorted((HERE / "keys").glob("*.json")):
    repo = repos / json.loads(kp.read_text(encoding="utf-8"))["repo"]
    subprocess.run([sys.executable, "-m", "aimanifest", "scan", str(repo), "--format", "cyclonedx",
                    "-o", str((out / kp.name).resolve())], check=True)
subprocess.run([sys.executable, str(HERE / "score.py"), str(out), "-v"], check=True)
