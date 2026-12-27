"""Runs the harness on the benchmark tasks, in the local sandbox, and records what it did.

    python -m bench.run --model gemini-helium --task pump-selection --config full --repeat 1

The model key comes from the environment (GEMINI_API_KEY and so on) and never enters the sandbox. Results go to
`bench/results/runs.jsonl`; spending is checked against `--cap` before every run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from bench import heldout  # noqa: E402, F401  (adds its task to the list)
from plumbwright import models  # noqa: E402

RESULTS = HERE / "results"
FLAGS = ("PW_TOOLKIT", "PW_MILESTONES", "PW_GATE", "PW_REVIEW")
# Every flag is set in every configuration, so a value left in the environment cannot change a run.
CONFIGS = {
    "full": dict.fromkeys(FLAGS, "1"),
    "no-review": {**dict.fromkeys(FLAGS, "1"), "PW_REVIEW": "0"},
    "bare": dict.fromkeys(FLAGS, "0"),
}


class LocalSession:
    """The part of `taskbridge.Session` that the harness uses, over the local sandbox instead of a WebSocket."""

    def __init__(self, root: Path, instruction: str, seconds: float, venv: str):
        self.root, self.instruction, self.workdir, self.venv = root, instruction, str(root), venv
        self.mcp_servers: list = []
        self.final_message = ""
        self.end = time.monotonic() + seconds
        self.start = time.monotonic()
        self.commands: list[str] = []

    def time_left(self) -> float:
        return self.end - time.monotonic()

    def _inside(self, path: str) -> Path:
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root):
            raise ValueError(f"{path} is outside {self.root}")
        return full

    async def exec(self, command: str, timeout_sec: int = 120) -> dict:
        self.commands.append(command)
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-I", str(HERE / "sandbox.py"), str(self.root), self.venv, "--", command,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, start_new_session=True)
        try:
            output, _ = await asyncio.wait_for(process.communicate(), timeout_sec)
        except TimeoutError:
            os.killpg(process.pid, 9)  # The group this call started.
            await process.wait()
            return {"exit_code": 124, "output": "", "timed_out": True}
        return {"exit_code": process.returncode, "output": output[:100_000].decode("utf-8", "replace"), "timed_out": False}

    async def read_file(self, path: str) -> bytes:
        return self._inside(path).read_bytes()

    async def write_file(self, path: str, data: bytes | str, append: bool = False) -> int:
        target = self._inside(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("ab" if append else "wb") as handle:
            handle.write(data.encode() if isinstance(data, str) else data)
        return target.stat().st_size

    async def log(self, text: str) -> None:
        self._write({"event": text[:500]})

    async def usage(self, model: str, prompt: int, output: int, cached: int) -> None:
        dollars = models.Usage(prompt, output, cached).cost(model) or 0.0
        self._write({"prompt": prompt, "output": output, "cached": cached, "dollars": round(dollars, 6)})

    def _write(self, entry: dict) -> None:
        """Written at once, so a run that is killed still shows what it did and what it cost."""
        entry = {"s": round(time.monotonic() - self.start), "run": self.root.name, **entry}
        with (RESULTS / "ledger.jsonl").open("a") as handle:
            handle.write(json.dumps(entry) + "\n")


def commit() -> str:
    """The commit that ran, with a mark when the files differ from it."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=HERE.parent, capture_output=True, text=True, check=False).stdout.strip()

    return git("rev-parse", "--short=12", "HEAD") + ("+changes" if git("status", "--porcelain", "--untracked-files=no", "--", ":!bench/results") else "")


def spent() -> float:
    path = RESULTS / "ledger.jsonl"
    return sum(json.loads(line).get("dollars", 0.0) for line in path.read_text().splitlines()) if path.exists() else 0.0


async def one(name: str, config: str, args: argparse.Namespace) -> dict:
    import harness
    from bench import tasks
    from plumbwright import tools

    task = tasks.TASKS[name]
    root = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=args.work)).resolve()
    (root / "tmp").mkdir()
    tasks.write_inputs(task, root)
    note = f"\nScratch files go to `{root}/tmp`; `/tmp` is not writable here."
    session = LocalSession(root, task.instruction.format(root=root) + note, args.minutes * 60, args.venv)
    tools.SCRATCH, tools.PW, tools.SEARCH = f"{root}/tmp", f"{root}/tmp/.pw/pw.pyz", str(root)
    model = models.from_env()
    job = harness.Task(session, model)
    started = time.monotonic()
    error = ""
    try:
        await asyncio.wait_for(job.run(), args.minutes * 60 + 30)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"[:300]
    finally:
        await model.client.aclose()
    criteria = task.grade(root)
    usage = job.budget.usage
    record = {
        "commit": commit(), "settings": {k: v for k, v in sorted(os.environ.items()) if k.startswith("PW_")},
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "task": name, "config": config, "model": model.name,
        "effort": model.effort or "default", "score": tasks.score(criteria), "met": sum(c.met for c in criteria), "criteria": len(criteria),
        "missed": [c.name + (" (hard)" if c.hard else "") for c in criteria if not c.met],
        "minutes": round((time.monotonic() - started) / 60, 2), "model_calls": job.budget.calls, "prompt_tokens": usage.prompt,
        "cached_tokens": usage.cached, "output_tokens": usage.output, "dollars": round(job.budget.spent, 4), "error": error,
        "events": [e["event"] for e in job.events if not e["event"].startswith("documents in")],
        "commands": dict(Counter("pw" if "pw.pyz" in c else "other" for c in session.commands)),
    }
    if args.keep:
        shutil.copytree(root / "output", RESULTS / "outputs" / f"{name}-{config}-{model.name}-{record['at'].replace(':', '')}", dirs_exist_ok=True)
    shutil.rmtree(root)
    return record


async def main() -> None:
    from bench import tasks

    parser = argparse.ArgumentParser()
    parser.add_argument("--task", action="append", choices=sorted(tasks.TASKS))
    parser.add_argument("--model", required=True)
    parser.add_argument("--config", choices=sorted(CONFIGS), default="full")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--minutes", type=float, default=30)
    parser.add_argument("--cap", type=float, default=8.0, help="total US dollars over every recorded run")
    parser.add_argument("--venv", required=True, help="Python environment the sandboxed commands may use")
    parser.add_argument("--work", required=True, help="folder for the temporary task folders")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--dollars", type=float, default=1.0, help="spending at which one run is told to finish")
    parser.add_argument("--rate", help="dollars per million tokens as INPUT,OUTPUT,CACHED, for a model without a known price")
    args = parser.parse_args()
    if args.rate:
        models.PRICES[args.model] = tuple(float(x) for x in args.rate.split(","))
    if len(models.PRICES.get(args.model, ())) != 3:
        raise SystemExit(f"no price is known for {args.model}, so --cap could not hold: give --rate INPUT,OUTPUT,CACHED")
    os.environ["MODEL_NAME"] = args.model
    # Every other setting is the default of the harness, whatever the shell has.
    for name in [n for n in os.environ if n.startswith("PW_") and n != "PW_EFFORT"]:
        del os.environ[name]
    os.environ.update(CONFIGS[args.config], PW_MAX_DOLLARS=str(args.dollars))
    # One process runs one configuration; parallel tasks need their own scratch folder, which the task folder gives.
    RESULTS.mkdir(exist_ok=True)
    for _ in range(args.repeat):
        for name in args.task or list(tasks.TASKS):
            if spent() >= args.cap:
                raise SystemExit(f"stopped: ${spent():.2f} spent, the cap is ${args.cap:.2f}")
            record = await one(name, args.config, args)
            with (RESULTS / "runs.jsonl").open("a") as handle:
                handle.write(json.dumps(record) + "\n")
            print(f"{name} {args.config} {args.model}: {record['score']} {record['met']}/{record['criteria']} ${record['dollars']} "
                  f"{record['minutes']} min missed={record['missed']} {record['error']}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
