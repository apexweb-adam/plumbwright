"""plumbwright: one engineer, mechanical checks at the hand-in, and one independent checker."""

from __future__ import annotations

import json
import os
import posixpath
import re
import shlex
import time
from collections.abc import Awaitable
from dataclasses import replace
from typing import Any

import taskbridge
from plumbwright import models, prompts, tools
from plumbwright.agent import Agent, Budget
from plumbwright.toolkit import bundle

FALLBACK_SEC = 6 * 3600
# Tokens in the conversation at which it is shortened, by context window.
COMPACT_AT = {"gpt-oss-120b": 85_000, "gemma-4-26b": 150_000, "glm-5.2": 130_000, "claude-opus-5-5": 400_000}

MAX_SHEETS = 12
SYSTEM_FOLDERS = ("/", "/tmp", "/usr", "/etc", "/bin", "/home", "/root", "/opt", "/mnt", "/var", "/data")


def flag(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default) not in ("0", "", "false")


def number(name: str, default: float) -> float:
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


def expected_outputs(instruction: str) -> list[str]:
    """Explicit deliverable file paths named in the assignment (under output/out/deliverables/submission)."""
    quoted = r"([\"'`])(/[^\"'`\n]+)\1"
    paths = [m[2].rstrip("/.,;)") for m in re.finditer(quoted, instruction)]
    paths += [p.rstrip("/.,;)") for p in re.findall(r"(?<![\w.])/(?:[\w.@+-]+/?)+", re.sub(quoted, " ", instruction))]
    return [p for p in dict.fromkeys(paths)
            if re.search(r"/(?:output|out|deliverables?|submission)/[^/]+\.\w{1,6}$", p)]


def mcp_text(result: dict[str, Any]) -> str:
    """The text of an MCP tool result; other content is named, because a model cannot use it as text."""
    parts = [str(c.get("text", "")) if c.get("type") == "text" else f"[{c.get('type')} content]" for c in result.get("content") or []]
    text = "\n".join(parts) or json.dumps(result.get("structuredContent") or {})
    return f"error: {text}" if result.get("isError") else text


class Task:
    """One session from the first message to the final one."""

    def __init__(self, session: Any, model: models.Model):
        self.session, self.model = session, model
        left = session.time_left()
        total = FALLBACK_SEC if left is None else max(1.0, left)
        # Fifteen minutes to close a six-hour task, a quarter of a short one.
        reserve = min(900.0, total * 0.25)
        self.budget = Budget(time.monotonic() + (total if left is None else left), total, number("PW_MAX_DOLLARS", 40.0), reserve)
        self.compact_at = int(number("PW_COMPACT_AT", COMPACT_AT.get(model.name, 300_000)))
        self.docs = session.workdir
        self.refusals = 0
        self.reviewed = False
        self.final = ""
        self.nudged_at = 0
        self.has_pw = False
        self.box: tools.Toolbox
        self.events: list[dict[str, Any]] = []

    async def log(self, text: str) -> None:
        self.events.append({"at": round(self.budget.total - self.budget.left(), 1), "event": text[:300]})
        await self.session.log(text)

    async def report(self, usage: models.Usage) -> None:
        await self.session.usage(self.model.name, usage.prompt, usage.output, usage.cached)

    # Preparation

    async def shell(self, command: str, timeout: int = 120) -> tuple[int, str]:
        return await self.box.shell(command, timeout)

    async def attempt(self, what: str, work: Awaitable[Any], otherwise: Any) -> Any:
        """Runs a helper step. The task goes on without it when the container refuses something."""
        try:
            return await work
        except taskbridge.Cancelled:
            raise
        except Exception as exc:
            await self.log(f"{what} failed: {type(exc).__name__}: {exc}")
            return otherwise

    async def find_docs(self) -> str:
        """The folder that holds the project documents: the one the instructions name, else the working directory."""
        home = self.session.workdir or "/"
        quoted = r"([\"'`])(/[^\"'`\n]+)\1"  # A name with spaces is only certain inside quotes.
        paths = [m[2].rstrip("/.,") for m in re.finditer(quoted, self.session.instruction)]
        paths += [p.rstrip("/.,") for p in re.findall(r"(?<![\w.])/(?:[\w.@+-]+/?)+", re.sub(quoted, " ", self.session.instruction))]
        paths += [posixpath.dirname(p) for p in paths if re.search(r"\.\w{1,5}$", p)]
        output, scratch = r"/(?:output|out|deliverables?|submission)(?:/|$)", re.escape(home.rstrip("/")) + r"/(?:scratch|te?mp|work)(?:/|$)"
        named = [p for p in dict.fromkeys(paths) if p and not re.search(output, p) and not re.match(scratch, p)][:20]
        if not named:
            return home
        _, text = await self.shell(f"for p in {' '.join(map(shlex.quote, named))}; do [ -d \"$p\" ] && echo \"$p\"; done")
        folders = [line for line in text.splitlines() if line in named and line not in SYSTEM_FOLDERS]
        # A project outside the working directory wins over the working directory itself.
        folders = [f for f in folders if f != home and not f.startswith(home.rstrip("/") + "/")] or folders
        if not folders:
            return home
        # Folders of one project are read from their common parent; of unrelated ones, the larger is read.
        common = posixpath.commonpath(folders)
        if common not in SYSTEM_FOLDERS:
            return common
        counts = {}
        for folder in folders:
            _, text = await self.shell(f"find {shlex.quote(folder)} -type f 2>/dev/null | head -5000 | wc -l")
            counts[folder] = int(text) if text.strip().isdigit() else 0
        return max(folders, key=lambda f: counts[f])

    async def prepare(self) -> str:
        """Puts the checking tool into the container and returns the list of documents."""
        self.docs = await self.attempt("the search for the documents", self.find_docs(), self.session.workdir or "/")
        if not flag("PW_TOOLKIT"):
            return ""
        await self.shell(f"mkdir -p {posixpath.dirname(tools.PW)}")
        await self.session.write_file(tools.PW, bundle.build())
        code, text = await self.shell(f"python3 {tools.PW} index --docs {shlex.quote(self.docs)}", 180)
        # Without Python 3.9 in the container the work goes on without the tool.
        self.has_pw = code == 0
        await self.log(f"documents in {self.docs}: {text.strip().splitlines()[-1] if self.has_pw and text.strip() else 'not indexed'}")
        return tools.clip(text, 12_000) if self.has_pw else ""

    async def add_mcp(self) -> None:
        for server in self.session.mcp_servers:
            url = server.get("url")
            if not url:
                continue
            client = taskbridge.MCPClient(self.session, url)
            try:
                await client.initialize()
                for tool in await client.list_tools():
                    async def call(args: dict[str, Any], client=client, name=tool["name"]) -> str:
                        return mcp_text(await client.call_tool(name, args))
                    self.box.add_remote(tool, call)
            except taskbridge.Cancelled:
                raise
            except Exception as exc:  # A tool server can fail in many ways, and the task goes on without it.
                await self.log(f"MCP server {url} is not usable: {exc}")
        self.box.fold()

    # While the engineer works

    async def missing(self, paths: list[str] | None = None) -> list[str]:
        """Declared outputs that do not exist; a folder counts once it holds a file."""
        targets = list(self.box.outputs if paths is None else paths)
        if not targets:
            return []
        test = " ".join(map(shlex.quote, targets))
        _, text = await self.shell(f"for p in {test}; do [ -n \"$(find \"$p\" -type f -size +0c 2>/dev/null | head -1)\" ] || echo \"$p\"; done")
        return [line for line in text.splitlines() if line in targets]

    async def watch(self, agent: Agent) -> str:
        """Milestones: outputs are declared early, and a first version of each exists early."""
        if not flag("PW_MILESTONES") or agent.calls - self.nudged_at < 12:
            return ""
        used = 1 - self.budget.left() / self.budget.total
        if not self.box.outputs:
            self.nudged_at = agent.calls
            return prompts.UNDECLARED if agent.calls >= 12 else ""
        if agent.calls < 24 and used < 0.2:
            return ""
        self.nudged_at = agent.calls
        if len(await self.missing()) == len(self.box.outputs):
            await self.log(f"no output after {agent.calls} tool calls")
            return prompts.FIRST_ISSUE.format(calls=agent.calls, left=self.budget.describe())
        return ""

    # At the hand-in

    async def inspect(self, args: dict[str, Any]) -> tuple[list[str], list[str]]:
        """Mechanical checks of the outputs. Returns the defects that block, and the ones to consider."""
        if not self.box.outputs:
            return ["set_outputs was never called: declare the output paths first"], []
        blocking = [f"{path} does not exist or is empty" for path in await self.missing()]
        declared_dirs = {posixpath.dirname(p) for p in self.box.outputs}
        declared_names = {posixpath.basename(p) for p in self.box.outputs}
        wrong_dir = [p for p in expected_outputs(self.session.instruction)
                     if p not in self.box.outputs
                     and (posixpath.basename(p) in declared_names or posixpath.dirname(p) not in declared_dirs)]
        for path in await self.missing(wrong_dir):
            blocking.append(f"{path} (named in the assignment) does not exist or is empty")
        consider: list[str] = []
        if not self.has_pw:
            return blocking, consider
        pw = f"python3 {tools.PW}"
        code, text = await self.shell(f"{pw} gate --root / {' '.join(map(shlex.quote, self.box.outputs))}", 180)
        if code not in (0, 1) or "blocking defects" not in text:
            consider.append(f"the check of the output files did not finish (exit code {code}): open every file yourself.\n{text[-500:]}")
        elif code == 1:
            blocking += [line for line in text.splitlines() if line.startswith("DEFECT") and "does not exist" not in line][:30]
        consider += [line for line in text.splitlines() if line.startswith("note:")][:10]
        register = args.get("register")
        if register is not None and not isinstance(register, str):
            consider.append("register must be one file path; no register was checked")
        elif register and register.strip():
            register = posixpath.join(self.session.workdir, register.strip())
            code, text = await self.shell(f"{pw} cite {shlex.quote(register)} --docs {shlex.quote(self.docs)}", 240)
            if code:
                consider.append(f"register {register}:\n{tools.clip(text, 7000)}")
        sheets = [] if args.get("calc_sheets") in (None, "") else args["calc_sheets"]
        if not isinstance(sheets, list) or not all(isinstance(s, str) and s.strip() for s in sheets) or len(sheets) > MAX_SHEETS:
            consider.append(f"calc_sheets must be a list of at most {MAX_SHEETS} file paths; no sheet was re-computed")
            sheets = []
        for sheet in sheets:
            code, text = await self.shell(f"{pw} calc {shlex.quote(posixpath.join(self.session.workdir, sheet.strip()))}", 60)
            if code:
                failed = "\n".join(line for line in text.splitlines() if not line.startswith("ok"))
                consider.append(f"calculation sheet {sheet}:\n{tools.clip(failed, 4000)}")
        return blocking, consider

    async def hand_in(self, call: models.Call) -> tuple[bool, str]:
        self.final = str(call.args.get("summary") or self.final)
        self.session.final_message = self.final  # Survives a cancel or a failure of the harness.
        closing = self.budget.closing()
        if flag("PW_GATE"):
            unchecked: tuple[list[str], list[str]] = ([], ["the checks could not run: open every output file yourself"])
            blocking, consider = await self.attempt("the check at the hand-in", self.inspect(call.args), unchecked)
            # Missing files are always worth another round. The softer checks get one round, because they can be wrong.
            limit = 4 if blocking else 1
            if (blocking or consider) and self.refusals < limit and not (closing and not blocking):
                self.refusals += 1
                await self.log(f"hand-in returned: {len(blocking)} blocking, {len(consider)} to consider")
                parts = ["Not handed in yet."]
                if blocking:
                    parts.append("Must be fixed:\n" + "\n".join(blocking))
                if consider:
                    parts.append("Check these, fix what is wrong, and keep what is right:\n" + "\n".join(consider))
                return False, "\n\n".join(parts) + "\n\nThen call finish again."
        if flag("PW_REVIEW") and not self.reviewed and not closing and self.budget.left() > self.budget.total * 0.2:
            self.reviewed = True
            if items := await self.attempt("the independent check", self.review(), []):
                return False, prompts.findings(items)
        await self.log("handed in")
        return True, "handed in"

    async def designer_files(self) -> list[str]:
        """Files the engineer made outside the outputs. The checker may not open them."""
        _, text = await self.shell(
            f"find {shlex.quote(tools.SEARCH)} {shlex.quote(self.docs)} {shlex.quote(tools.SCRATCH)} -xdev "
            f"\\( -path /proc -o -path /sys -o -path /usr -o -path {posixpath.dirname(tools.PW)} \\) -prune -o "
            f"-newer {tools.PW} -type f -size +0c "
            r"\( -name '*.py' -o -name '*.sh' -o -name '*.js' -o -name '*.ipynb' -o -name '*.md' -o -name '*.txt' -o -name '*.json' "
            r"-o -name '*.pkl' -o -name '*.csv' \) -print 2>/dev/null | head -400", 60)
        outputs = tuple(self.box.outputs)
        return [p for p in dict.fromkeys(text.splitlines())
                if p.startswith("/") and "/site-packages/" not in p and not any(p == o or p.startswith(o.rstrip("/") + "/") for o in outputs)]

    async def review(self) -> list[dict[str, Any]]:
        """One pass by a checker who starts from the assignment and the outputs only."""
        hidden = await self.designer_files() if self.has_pw else []
        # A script is refused by name from any folder; other files by full path, since a copy may be part of an output.
        scripts = {posixpath.basename(p) for p in hidden if p.endswith((".py", ".sh", ".js", ".ipynb"))}
        names = {n for n in scripts | set(hidden) if len(n) > 4}

        def refuse(command: str) -> str:
            hit = next((n for n in names if re.search(rf"(?<![\w.-]){re.escape(n)}(?![\w-])", command)), "")
            return f"{hit} belongs to the designer; work from the documents and the outputs" if hit else ""

        share = min(self.budget.left() * 0.35, 5400.0)
        budget = replace(self.budget, deadline=time.monotonic() + share, total=share, reserve=share * 0.2, usage=models.Usage(),
                         spent=0.0, calls=0, dollars=max(0.0, min((self.budget.dollars - self.budget.spent) * 0.5, self.budget.dollars * 0.25)))
        box = tools.Toolbox(self.session, [tools.BASH, tools.WRITE, tools.VIEW, tools.REPORT], self.model.images, refuse, budget.left)
        items: list[dict[str, Any]] = []

        async def close(call: models.Call) -> tuple[bool, str]:
            found = call.args.get("findings")
            if not isinstance(found, list):
                return False, "error: findings must be a list"
            items.extend(f for f in found if isinstance(f, dict))
            return True, "received"

        system = prompts.CHECKER.format(scratch=tools.SCRATCH) + (prompts.TOOLKIT.format(pw=tools.PW, docs=self.docs) if self.has_pw else "")
        checker = Agent(self.model, system, prompts.check_request(self.session.instruction, self.box.outputs), box, budget,
                        closing_tool="report", closer=close, compact_at=self.compact_at, max_calls=int(number("PW_REVIEW_CALLS", 60)),
                        log=lambda text: self.log(f"checker: {text}"), report=self.report)
        await self.log(f"checker starts; {len(hidden)} designer files are off limits")
        await checker.run()
        self.budget.usage += budget.usage
        self.budget.spent += budget.spent
        self.budget.calls += budget.calls
        items.sort(key=lambda f: f.get("severity") != "hard")
        await self.log(f"checker reports {len(items)} findings after {checker.calls} tool calls")
        return items[:20]

    async def run(self) -> str:
        self.box = tools.Toolbox(self.session, [tools.BASH, tools.WRITE, tools.EDIT, tools.VIEW, tools.OUTPUTS, tools.FINISH],
                                 self.model.images, longest=lambda: self.budget.left() - self.budget.reserve * 0.1)
        listing = await self.attempt("the setup of the checking tool", self.prepare(), "")
        if models.Usage().cost(self.model.name) is None:
            await self.log(f"no price is known for {self.model.name}: time and calls limit this run, not money")
        await self.add_mcp()
        system = prompts.ENGINEER + (prompts.TOOLKIT.format(pw=tools.PW, docs=self.docs) if self.has_pw else "")
        engineer = Agent(self.model, system, prompts.assignment(self.session.instruction, self.session.workdir, listing, self.docs), self.box,
                         self.budget, closing_tool="finish", closer=self.hand_in, compact_at=self.compact_at,
                         max_calls=int(number("PW_MAX_CALLS", 1200)),
                         watch=lambda agent: self.attempt("the milestone check", self.watch(agent), ""), log=self.log, report=self.report)
        accepted = await engineer.run()
        if not accepted:
            await self.log(f"stopped without an accepted hand-in after {engineer.calls} tool calls")
        cost = f"${self.budget.spent:.2f}" if self.budget.usage.cost(self.model.name) is not None else "cost unknown"
        await self.log(f"{engineer.calls} tool calls, {self.budget.calls} model calls, {self.budget.usage}, {cost}")
        return self.final or engineer.last_text or "The outputs are in the requested location."


async def solve(session: Any) -> str:
    """The entry point `serve.py` gives to the protocol bridge."""
    model = models.from_env()
    task = Task(session, model)
    try:
        return await task.run()
    except taskbridge.Cancelled:
        raise
    except Exception as exc:  # The files on disk are graded even when the harness fails.
        await session.log(f"harness error: {type(exc).__name__}: {exc}")
        return task.final or "The run stopped early; the outputs written so far are in the requested location."
    finally:
        await model.client.aclose()
