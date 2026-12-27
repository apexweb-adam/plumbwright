"""Turns bench/results/runs.jsonl into the tables of BENCHMARKS.md: python -m bench.summary [RUNS_FILE]"""

from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

RUNS = Path(__file__).parent / "results/runs.jsonl"


def read(path: Path = RUNS) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def cells(runs: list[dict]) -> dict[tuple[str, str], dict]:
    """Per model and configuration: the mean over tasks of the mean over runs, so a task with more runs does not weigh more."""
    groups: dict[tuple[str, str], dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for run in runs:
        groups[run["model"], run["config"]][run["task"]].append(run)

    def mean(tasks: dict[str, list[dict]], key: str) -> float:
        return statistics.mean(statistics.mean(r[key] for r in some) for some in tasks.values())

    return {key: {"tasks": len(tasks), "runs": sum(map(len, tasks.values())), "score": mean(tasks, "score"), "dollars": mean(tasks, "dollars"),
                  "minutes": mean(tasks, "minutes"), "full": sum(r["score"] == 1 for some in tasks.values() for r in some),
                  "hard": sum(not any("(hard)" in m for m in r["missed"]) for some in tasks.values() for r in some)}
            for key, tasks in groups.items()}


def pairs(runs: list[dict]) -> dict[str, tuple[int, dict, dict]]:
    """Per model: the number of tasks that both configurations finished, and both results over exactly those tasks."""
    found = {}
    for model in sorted({r["model"] for r in runs}):
        done = {c: {r["task"] for r in runs if (r["model"], r["config"]) == (model, c)} for c in ("bare", "full")}
        if shared := done["bare"] & done["full"]:
            some = cells([r for r in runs if r["model"] == model and r["task"] in shared])
            found[model] = (len(shared), some[model, "bare"], some[model, "full"])
    return found


def main(path: Path) -> None:
    runs = read(path)
    print("| Model | Tasks finished by both | Score without checks | Score with checks | Cost without | Cost with |\n|---|---|---|---|---|---|")
    for model, (tasks, bare, full) in pairs(runs).items():
        print(f"| {model} | {tasks} | {bare['score']:.3f} ({bare['hard']} of {bare['runs']} runs meet every hard requirement) "
              f"| {full['score']:.3f} ({full['hard']} of {full['runs']}) | ${bare['dollars']:.3f} | ${full['dollars']:.3f} |")
    print()
    print("| Model | Harness | Runs | Mean score | Runs with every hard requirement | Cost per task | Minutes per task |\n|---|---|---|---|---|---|---|")
    for (model, config), c in sorted(cells(runs).items()):
        print(f"| {model} | {config} | {c['runs']} over {c['tasks']} tasks | {c['score']:.3f} | {c['hard']} of {c['runs']} "
              f"| ${c['dollars']:.3f} | {c['minutes']:.1f} |")
    print("\n| Model | Harness | Task | Scores | Dollars | Missed |\n|---|---|---|---|---|---|")
    groups = defaultdict(list)
    for run in runs:
        groups[run["model"], run["config"], run["task"]].append(run)
    for (model, config, task), some in sorted(groups.items()):
        missed = "; ".join(", ".join(r["missed"][:4]) + (f" and {len(r['missed']) - 4} more" if len(r["missed"]) > 4 else "") or "nothing" for r in some)
        scores, dollars = ", ".join(format(r["score"], "g") for r in some), ", ".join(format(r["dollars"], ".3f") for r in some)
        print(f"| {model} | {config} | {task} | {scores} | {dollars} | {missed if any(r['missed'] for r in some) else ''} |")
    print(f"\nTotal: {len(runs)} runs, ${sum(r['dollars'] for r in runs):.2f}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RUNS)
