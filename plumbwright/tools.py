"""The tools an agent can call. Every one of them runs inside the task container, through the session."""

from __future__ import annotations

import json
import os
import posixpath
import re
import shlex
from collections.abc import Awaitable, Callable
from typing import Any

from .models import Call, Result

KEEP = 16_000
MANY_TOOLS, LONG_SCHEMAS = 40, 40_000  # Above either, the task's own tools are looked up instead of declared one by one.
SCRATCH = os.environ.get("PW_SCRATCH", "/tmp")
PW = f"{SCRATCH}/.pw/pw.pyz"
SEARCH = os.environ.get("PW_SEARCH", "/")  # Where a designer can have left files.
IMAGES = (".png", ".jpg", ".jpeg", ".webp")


def image_type(data: bytes) -> str:
    """The type of an image by its content: a model API refuses the whole request when the type is wrong."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data.rstrip(b"\0").endswith(b"IEND\xaeB`\x82"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""


def schema(name: str, description: str, required: list[str], **properties: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}


STRING, INTEGER = {"type": "string"}, {"type": "integer"}
STRINGS = {"type": "array", "items": STRING}

BASH = schema("bash", "Run a shell command in the task container. The working directory resets between calls; files persist.",
              ["command"], command=STRING, timeout_sec={**INTEGER, "description": "At most 600. Default 120."})
WRITE = schema("write_file", "Create or replace a text file. Parent folders are created.", ["path", "content"], path=STRING, content=STRING)
EDIT = schema("edit_file", "Replace one exact, unique piece of text in a file.", ["path", "old", "new"], path=STRING, old=STRING, new=STRING)
VIEW = schema("view_image", "Look at a PNG, JPEG or WebP file. Render a PDF page or a drawing to PNG first.", ["path"], path=STRING)
OUTPUTS = schema("set_outputs", "Declare the output files or folders the instructions ask for, as absolute paths. Call it once you "
                 "have read the instructions; call it again if the list changes.", ["paths"], paths=STRINGS)
FINISH = schema("finish", "Hand in. The outputs are checked first; blocking defects come back to you.", ["summary"],
                summary={**STRING, "description": "The final message for the person who asked for the work."},
                register={**STRING, "description": "Absolute path of the requirements register, if the instructions ask for one. It may "
                                                   "be a working copy when the register is delivered inside an archive."},
                calc_sheets={**STRINGS, "description": "Absolute paths of `pw calc` sheets to re-compute."})
FIND_TOOLS = schema("find_tools", "", ["query"], query={**STRING, "description": "Words from the name or the purpose."})
CALL_TOOL = {"name": "call_tool", "description": "Call one tool found with find_tools.", "parameters": {
    "type": "object", "properties": {"name": STRING, "arguments": {"type": "object"}}, "required": ["name", "arguments"]}}
REPORT = schema("report", "Hand in the check.", ["findings"], findings={
    "type": "array", "items": {"type": "object", "required": ["output", "claim", "source", "expected", "severity"], "properties": {
        "output": {**STRING, "description": "File and place in it."}, "claim": {**STRING, "description": "What the output says."},
        "source": {**STRING, "description": "Document and clause, or the calculation, that contradicts it."},
        "expected": {**STRING, "description": "What it should say, with units."},
        "severity": {"type": "string", "enum": ["hard", "minor"]}}}})


def clip(text: str, keep: int = KEEP) -> str:
    """The head and the tail of a long output: errors are usually at the end, headings at the start."""
    if len(text) <= keep:
        return text
    head = keep * 2 // 3
    return f"{text[:head]}\n[... {len(text) - keep} characters left out; narrow the command to see them ...]\n{text[-(keep - head):]}"


class Toolbox:
    """Runs tool calls against one session. `refuse` may veto a shell command by returning the reason."""

    def __init__(self, session: Any, tools: list[dict[str, Any]], images: bool = True,
                 refuse: Callable[[str], str] | None = None, longest: Callable[[], float] | None = None):
        self.session, self.images, self.refuse, self.longest = session, images, refuse, longest
        self.schemas = [t for t in tools if images or t is not VIEW]
        self.outputs: list[str] = []
        self.remote: dict[str, Callable[[dict[str, Any]], Awaitable[str]]] = {}
        self.catalog: list[dict[str, Any]] = []

    def add_remote(self, tool: dict[str, Any], run: Callable[[dict[str, Any]], Awaitable[str]]) -> None:
        """Adds a tool of one of the task's own MCP servers."""
        name = re.sub(r"[^A-Za-z0-9_-]", "_", str(tool.get("name", "")))[:60]
        taken = {t["name"] for t in self.schemas}
        while not name or name in taken:
            name = f"mcp_{name}"
        parameters = tool.get("inputSchema") or {"type": "object", "properties": {}}
        self.schemas.append({"name": name, "description": str(tool.get("description") or "")[:2000], "parameters": parameters})
        self.remote[name] = run

    def fold(self) -> None:
        """A long list of remote tools would fill the context: two tools to look them up and call them take its place."""
        remote = [t for t in self.schemas if t["name"] in self.remote]
        if len(remote) <= MANY_TOOLS and len(json.dumps(remote)) <= LONG_SCHEMAS:
            return
        self.catalog = remote
        names = ", ".join(t["name"] for t in remote)
        about = f"Search the {len(remote)} tools this task offers; shows the arguments of the best matches. Names: {clip(names, 3000)}"
        self.schemas = [t for t in self.schemas if t["name"] not in self.remote] + [{**FIND_TOOLS, "description": about}, CALL_TOOL]

    def search(self, query: Any) -> str:
        words = set(re.findall(r"[a-z0-9]+", str(query).lower()))

        def rank(tool: dict[str, Any]) -> int:
            name, about = tool["name"].lower(), tool["description"].lower()
            return sum(3 * (w in name) + (w in about) for w in words) + 10 * (name == str(query).strip().lower())

        best = [t for t in sorted(self.catalog, key=rank, reverse=True) if rank(t)][:8]
        return "\n\n".join(clip(json.dumps(t), 6000) for t in best) or "no tool matches; try other words"

    def _path(self, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("the path is missing")
        return posixpath.normpath(posixpath.join(self.session.workdir, value.strip()))

    async def shell(self, command: str, timeout: int = 120) -> tuple[int, str]:
        if self.longest is not None:
            timeout = min(timeout, int(self.longest()))
        done = await self.session.exec(command, timeout_sec=max(1, min(timeout, 600)))
        text = str(done.get("output", ""))
        if done.get("timed_out"):
            text += f"\n[stopped after {timeout} s; run long work in the background and poll a log file]"
        code = done.get("exit_code")
        return (code if isinstance(code, int) else -1), text

    async def run(self, call: Call) -> Result:
        """Never raises for a bad call: the model reads the reason and corrects itself."""
        args = call.args
        if "_unreadable" in args:
            return Result(call, f"error: the arguments are not a JSON object: {args['_unreadable']}")
        try:
            if call.name in self.remote:
                return Result(call, clip(await self.remote[call.name](args)))
            if self.catalog and call.name == "find_tools":
                return Result(call, clip(self.search(args.get("query"))))
            if self.catalog and call.name == "call_tool":
                name, given = args.get("name"), args.get("arguments")
                if name not in self.remote or not isinstance(given, dict):
                    raise ValueError("name must be a tool shown by find_tools, and arguments an object")
                return Result(call, clip(await self.remote[name](given)))
            if call.name == "bash":
                command = args.get("command")
                if not isinstance(command, str) or not command.strip():
                    raise ValueError("the command is missing")
                if self.refuse and (reason := self.refuse(command)):
                    return Result(call, f"refused: {reason}")
                limit = args.get("timeout_sec")
                code, text = await self.shell(command, limit if isinstance(limit, int) and limit > 0 else 120)
                return Result(call, clip(text) + (f"\n[exit code {code}]" if code else "") or "(no output)")
            if call.name == "write_file":
                path, content = self._path(args.get("path")), args.get("content")
                if not isinstance(content, str):
                    raise ValueError("the content is missing")
                await self.shell(f"mkdir -p {shlex.quote(posixpath.dirname(path))}")
                size = await self.session.write_file(path, content)
                return Result(call, f"wrote {size} bytes to {path}")
            if call.name == "edit_file":
                path, old, new = self._path(args.get("path")), args.get("old"), args.get("new")
                if not isinstance(old, str) or not old or not isinstance(new, str):
                    raise ValueError("old and new must be text")
                text = (await self.session.read_file(path)).decode("utf-8")
                if (count := text.count(old)) != 1:
                    raise ValueError(f"the old text occurs {count} times in {path}, it must occur once")
                await self.session.write_file(path, text.replace(old, new))
                return Result(call, f"edited {path}")
            if call.name == "view_image":
                path = self._path(args.get("path"))
                if posixpath.splitext(path)[1].lower() not in IMAGES:
                    raise ValueError("only PNG, JPEG and WebP files can be viewed")
                data = await self.session.read_file(path)
                if len(data) > 6_000_000:
                    raise ValueError("the image is over 6 MB: crop it or lower its resolution")
                if not (mime := image_type(data)):
                    raise ValueError("the content is not a complete PNG, JPEG or WebP image")
                return Result(call, f"{path}, {len(data)} bytes", data, mime)
            if call.name == "set_outputs":
                paths = args.get("paths")
                if not isinstance(paths, list) or not paths:
                    raise ValueError("paths must be a list with at least one path")
                self.outputs = [self._path(p) for p in paths]
                return Result(call, f"outputs: {', '.join(self.outputs)}")
            names = ", ".join(t["name"] for t in self.schemas)
            return Result(call, f"error: there is no tool {call.name!r}; the tools are {names}")
        except (ValueError, UnicodeDecodeError) as exc:
            return Result(call, f"error: {exc}")
        except Exception as exc:
            if type(exc).__name__ == "Cancelled":
                raise
            return Result(call, f"error: {type(exc).__name__}: {str(exc)[:500]}")
