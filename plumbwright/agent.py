"""The agent loop: one conversation, its budget, and what happens when either runs long."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace

from . import prompts
from .models import Call, ContextOverflow, Model, ModelError, Reply, Result, Turn, Usage
from .tools import Toolbox

PARALLEL = 4
KEEP_TURNS = 16  # Tool outputs of the newest turns are never shortened.
STUB = 600


@dataclass
class Budget:
    """Time and money for one task. The clock is the only hard limit the evaluator sets."""

    deadline: float
    total: float
    dollars: float
    reserve: float = 0.0  # Kept back at the end for the hand-in.
    usage: Usage = field(default_factory=Usage)
    spent: float = 0.0
    calls: int = 0

    def left(self) -> float:
        return self.deadline - time.monotonic()

    def closing(self) -> bool:
        return self.left() <= self.reserve or self.spent >= self.dollars

    def over(self) -> bool:
        """Past the point where even the hand-in must stop."""
        return self.left() <= self.reserve * 0.15 or self.spent >= self.dollars * 1.15

    def describe(self) -> str:
        return f"{max(0, self.left()) / 60:.0f} of {self.total / 60:.0f} minutes left"

    def book(self, usage: Usage, model: str) -> None:
        self.usage += usage
        self.spent += usage.cost(model) or 0.0


def shorten(turns: list[Turn], keep_turns: int = KEEP_TURNS) -> tuple[list[Turn], int]:
    """Cuts old tool outputs and drops old images. Returns the new history and the number of characters saved."""
    edge = max(1, len(turns) - keep_turns)
    kept, saved = [], 0
    for turn in turns[:edge]:
        if turn.role != "tools":
            kept.append(turn)
            continue
        results = []
        for r in turn.results:
            text = r.text
            if len(text) > STUB * 2:
                text = f"{text[:STUB]}\n[older output shortened: run the command again if you need the rest]"
            saved += len(r.text) - len(text) + len(r.image) // 200
            results.append(Result(r.call, text))
        kept.append(replace(turn, results=results))
    return kept + turns[edge:], saved


class Agent:
    """Drives one model through one conversation until `closer` accepts a hand-in."""

    def __init__(self, model: Model, system: str, first: str, tools: Toolbox, budget: Budget, *, closing_tool: str,
                 closer: Callable[[Call], Awaitable[tuple[bool, str]]], compact_at: int, max_calls: int,
                 watch: Callable[[Agent], Awaitable[str]] | None = None,
                 log: Callable[[str], Awaitable[None]] | None = None,
                 report: Callable[[Usage], Awaitable[None]] | None = None):
        self.model, self.system, self.tools, self.budget = model, system, tools, budget
        self.turns = [Turn("user", first)]
        self.closing_tool, self.closer, self.watch = closing_tool, closer, watch
        self.compact_at, self.max_calls = compact_at, max_calls
        self._log, self._report = log, report
        self.calls = 0  # Tool calls made in this conversation.
        self.last_text = ""
        self.warned = False
        self.prompt_size = 0

    async def log(self, text: str) -> None:
        if self._log:
            await self._log(text)

    async def ask(self, tools: bool = True) -> Reply:
        # Leave time to write a reply off and still hand in.
        allowance = max(20.0, self.budget.left() - self.budget.reserve * 0.1)
        reply = await self.model.ask(self.system, self.turns, self.tools.schemas if tools else [], allowance)
        self.budget.book(reply.usage, self.model.name)
        self.budget.calls += 1
        self.prompt_size = reply.usage.prompt + reply.usage.output
        if self._report:
            await self._report(reply.usage)
        return reply

    async def compact(self) -> None:
        """First shortens old outputs; when that saves too little, replaces the history with a handover note."""
        self.turns, saved = shorten(self.turns)
        await self.log(f"compact: shortened old outputs by {saved} characters at {self.prompt_size} tokens")
        if saved / 4 >= self.compact_at * 0.3:
            self.prompt_size -= saved // 4
            return
        first = self.turns[0]
        self._say(prompts.HANDOVER)
        reply = await self.ask(tools=False)
        # The provider's own parts of the note are bound to the old history: keep the text only.
        self.turns = [Turn("user", f"{first.text}\n\n{prompts.RESUME.format(notes=reply.turn.text)}")]
        self.prompt_size = 0
        await self.log("compact: replaced the history with a handover note")

    def _say(self, text: str) -> None:
        """Adds a message from the harness, joined to the last one when that is not the model's."""
        last = self.turns[-1]
        if last.role == "model":
            self.turns.append(Turn("user", text))
        else:
            self.turns[-1] = replace(last, text=f"{last.text}\n\n{text}".strip())

    async def _step(self) -> bool:
        """One reply and its tool calls. Returns True when the work was handed in."""
        reply = await self.ask()
        self.turns.append(reply.turn)
        self.last_text = reply.turn.text or self.last_text
        if not reply.turn.calls:
            self._say(prompts.CUT if reply.cut else prompts.SILENT)
            return False
        gate = asyncio.Semaphore(PARALLEL)

        async def work(call: Call) -> Result:
            async with gate:
                return await self.tools.run(call)

        # Calls that only read may overlap; a write must not race the command that uses it.
        ordinary = [c for c in reply.turn.calls if c.name != self.closing_tool]
        if all(c.name == "view_image" for c in ordinary):
            results = list(await asyncio.gather(*(work(c) for c in ordinary)))
        else:
            results = [await work(c) for c in ordinary]
        done = False
        for call in reply.turn.calls:
            if call.name == self.closing_tool:
                if "_unreadable" in call.args:
                    accepted, text = False, "error: the arguments are not a JSON object"
                elif done:
                    accepted, text = False, "already handed in"
                else:
                    accepted, text = await self.closer(call)
                done = done or accepted
                results.append(Result(call, text))
        self.calls += len(reply.turn.calls)
        order = {id(c): i for i, c in enumerate(reply.turn.calls)}
        results.sort(key=lambda r: order[id(r.call)])
        self.turns.append(Turn("tools", results=results))
        return done

    async def run(self) -> bool:
        """Returns True when `closer` accepted a hand-in, False when the budget ended first."""
        overflowed = failures = silent = 0
        while not self.budget.over() and self.calls < self.max_calls:
            if self.budget.closing() and not self.warned:
                self.warned = True
                self._say(prompts.WRAP_UP.format(left=self.budget.describe()))
                await self.log("closing the task")
            elif self.watch and (note := await self.watch(self)):
                self._say(note)
            before = self.calls
            try:
                if self.prompt_size > self.compact_at:
                    await self.compact()
                if await self._step():
                    return True
                failures = 0
            except ContextOverflow:
                overflowed += 1
                await self.log("the context overflowed")
                if overflowed > 3:
                    return False
                self.turns, _ = shorten(self.turns, keep_turns=max(2, KEEP_TURNS >> (2 * overflowed)))
                continue
            except ModelError as exc:
                failures += 1
                await self.log(f"model call failed: {exc}")
                if failures >= 3:
                    return False
                continue
            silent = 0 if self.calls > before else silent + 1
            if silent >= 4:
                return False
        return False
