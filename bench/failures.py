"""Where one published run lost its points: a table over the 29 dev tasks.

    python -m bench.failures PATH_TO/submission-template

Reads the manifest, trajectories and deliverables in Google's submission template (Pi with Claude Opus 5.5) and runs
plumbwright's own gate over the deliverables. The bands follow the scoring stated in the task instructions: most tasks pay
at most 0.4 for the share of requirements met, and the other 0.6 only when the hard requirements hold.
"""

from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

from plumbwright.toolkit import gate

BANDS = ("no file delivered", "file delivered, scored 0", "scored above 0, up to 0.4", "partial (0.4 to 0.9)", "nearly full (over 0.9)")


def band(reward: float, files: int) -> str:
    if not files:
        return BANDS[0]
    if reward <= 0:
        return BANDS[1]
    return BANDS[2] if reward <= 0.4 else BANDS[3] if reward <= 0.9 else BANDS[4]


def names_inside(path: Path) -> set[str]:
    if path.suffix == ".zip":
        with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as archive:
            return {path.name} | {Path(n).name for n in archive.namelist() if not n.endswith("/")}
    return {path.name}


def main(root: Path) -> dict:
    tasks = json.loads((root / "artifacts/manifest.json").read_text())["tasks"]
    rows = []
    for name, entry in sorted(tasks.items(), key=lambda item: item[1]["reward"]):
        folder = root / "artifacts" / name
        files = [p for p in sorted((folder / "files").rglob("*")) if p.is_file()] if (folder / "files").is_dir() else []
        wanted = {n for p in files for n in names_inside(p)}
        steps = json.loads((folder / "trajectory.json").read_text())["steps"]
        named = re.compile("|".join(rf"(?<![\w.-]){re.escape(n)}(?![\w-]|\.\w)" for n in wanted) or r"(?!)")
        first = next((i for i, step in enumerate(steps, 1) for call in step.get("tool_calls") or []
                      if named.search(json.dumps(call.get("arguments", {})).replace("\\n", " "))), None)
        defects = [d for p in files for d in gate.inspect(p.name, p.read_bytes())]
        rows.append({"task": name, "reward": entry["reward"], "band": band(entry["reward"], len(files)), "files": len(files), "steps": len(steps),
                     "first_mention_step": first,
                     "blocking": [f"{d.path}: {d.message}" for d in defects if d.blocking], "notes": [d.message for d in defects if not d.blocking]})
    counts = Counter(row["band"] for row in rows)
    return {"mean": sum(r["reward"] for r in rows) / len(rows), "bands": {b: counts[b] for b in BANDS},
            "lost": {b: round(sum(1 - r["reward"] for r in rows if r["band"] == b), 3) for b in BANDS}, "tasks": rows}


if __name__ == "__main__":
    result = main(Path(sys.argv[1]))
    (Path(__file__).parent / "results/failures.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: result[k] for k in ("mean", "bands", "lost")}, indent=1))
    for row in result["tasks"]:
        print(f"{row['task']:42} {row['reward']:.3f} {row['files']:2} files  first named at step {row['first_mention_step']} of {row['steps']}"
              f"  {'; '.join(row['blocking'] + row['notes'])[:150]}")
