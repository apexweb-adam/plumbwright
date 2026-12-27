"""A scripted model and an in-memory task container."""

import asyncio
import subprocess
from pathlib import Path

from plumbwright.models import Call, Model, Reply, Turn, Usage


class ScriptedModel(Model):
    """Replies from a list. An item is a list of (tool, args), a string, or an exception to raise."""

    def __init__(self, script, name="gemini-helium"):
        self.name, self.script, self.effort, self.images = name, list(script), "", True
        self.seen, self.lost = [], Usage()

    async def ask(self, system, turns, tools, budget=None):
        self.seen.append((system, list(turns), [t["name"] for t in tools]))
        item = self.script.pop(0) if self.script else "nothing left to say"
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item(turns)
        calls = [Call(f"c{len(self.seen)}-{i}", name, args) for i, (name, args) in enumerate(item)] if isinstance(item, list) else []
        text = item if isinstance(item, str) else ""
        return Reply(Turn("model", text, calls, raw=[]), Usage(1000, 100, 500))


class DiskSession:
    """Runs commands with bash in a temporary folder; the tests only pass commands written here."""

    def __init__(self, root: Path, instruction: str, seconds: float = 3600):
        self.root, self.workdir, self.instruction = root, str(root), instruction
        self.mcp_servers, self.final_message, self.logs, self.seconds = [], "", [], seconds
        self.reported = []

    def time_left(self):
        return self.seconds

    async def exec(self, command, timeout_sec=120):
        done = await asyncio.to_thread(subprocess.run, ["bash", "-c", command], cwd=self.root, capture_output=True, text=True, timeout=30)
        return {"exit_code": done.returncode, "output": done.stdout + done.stderr, "timed_out": False}

    async def read_file(self, path):
        return Path(path).read_bytes()

    async def write_file(self, path, data, append=False):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(data.encode() if isinstance(data, str) else data)
        return len(data)

    async def log(self, text):
        self.logs.append(text)

    async def usage(self, *args):
        self.reported.append(args)
