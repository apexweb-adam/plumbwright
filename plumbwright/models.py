"""One conversation format over three model APIs: Gemini, Anthropic Messages and OpenAI Chat Completions.

Each reply keeps the provider's own parts and sends them back unchanged. Gemini rejects a tool call that comes back without
its thought signature, and Claude needs its thinking blocks, so a translated history is not enough.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import random
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

# US dollars per million tokens: input, output, cached input. Published list prices, read on 2026-12-27.
# Claude's surcharge for writing to the cache (1.25 times the input price) is not counted, so its cost here is a little low.
PRICES = {
    "gemini-4-neon": (3.00, 15.00, 0.15),
    "gemini-4-hydrogen": (1.50, 7.50, 0.075),
    "gemini-helium": (1.50, 7.50, 0.075),
    "gemini-3.8-flash": (0.75, 3.75, 0.075),
    "gemini-4-argon": (4.00, 20.00, 0.20),
    "claude-opus-5-5": (4.00, 20.00, 0.20),
}
MAX_OUTPUT = 32_000
ATTEMPTS = 7
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class Result:
    call: Call
    text: str
    image: bytes = b""
    mime: str = "image/png"


@dataclass
class Turn:
    """`role` is user, model or tools."""

    role: str
    text: str = ""
    calls: list[Call] = field(default_factory=list)
    results: list[Result] = field(default_factory=list)
    raw: Any = None


@dataclass(frozen=True)
class Usage:
    prompt: int = 0  # Every input token, cached ones included.
    output: int = 0
    cached: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(self.prompt + other.prompt, self.output + other.output, self.cached + other.cached)

    def cost(self, model: str) -> float | None:
        if model not in PRICES:
            return None
        per_input, per_output, per_cached = PRICES[model]
        return ((self.prompt - self.cached) * per_input + self.cached * per_cached + self.output * per_output) / 1e6


@dataclass(frozen=True)
class Reply:
    turn: Turn
    usage: Usage
    cut: bool = False  # The reply stopped at the output limit.


class ModelError(RuntimeError):
    """The model API refused the request, or kept failing."""


class Rejected(ModelError):
    """The API will never accept this request as it is: sending it again unchanged is a waste."""

    def __init__(self, status: int, text: str):
        super().__init__(f"HTTP {status}: {text}")
        self.status = status


class ContextOverflow(ModelError):
    """The conversation is longer than the model's window."""


class _Retry(Exception):
    def __init__(self, reason: str, after: float = 0.0):
        super().__init__(reason)
        self.after = after


def _json(text: str) -> dict[str, Any]:
    """Tool arguments as an object; an unreadable string is passed on so the tool can say what is wrong."""
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {"_unreadable": text[:500]}
    return value if isinstance(value, dict) else {"_unreadable": text[:500]}


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {} if value is None else {"_unreadable": str(value)[:500]}


def _usage(prompt: Any, *output: Any, cached: Any = 0) -> Usage:
    """Token counts from an API. Gateways send null for a field they leave out."""
    whole = [n if type(n) is int and n > 0 else 0 for n in (prompt, cached, *output)]
    return Usage(whole[0], sum(whole[2:]), min(whole[1], whole[0]))


class Model:
    """A model behind one API. Subclasses build the request and read the stream."""

    images = True

    def __init__(self, name: str, base: str, key: str, effort: str = "", client: httpx.AsyncClient | None = None):
        self.name, self.base, self.key, self.effort = name, base.rstrip("/"), key, effort
        self.seen = Usage()  # What the running attempt has reported.
        self.lost = Usage()  # Tokens of attempts that gave no reply. They are billed all the same.
        # A reasoning model can stay silent for many minutes before its first token.
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(1500, connect=30))

    def request(self, system: str, turns: list[Turn], tools: list[dict[str, Any]]) -> tuple[str, dict[str, str], dict[str, Any]]:
        raise NotImplementedError

    async def read(self, events: AsyncIterator[dict[str, Any]]) -> Reply:
        raise NotImplementedError

    async def _events(self, response: httpx.Response) -> AsyncIterator[dict[str, Any]]:
        async for line in response.aiter_lines():
            data = line[5:].strip() if line.startswith("data:") else ""
            if not data or data == "[DONE]":
                continue
            try:
                event = json.loads(data)
            except ValueError:
                raise _Retry("the stream sent a line that is not JSON") from None
            if isinstance(event, dict):
                if error := event.get("error"):
                    raise _Retry(f"stream error: {str(error)[:300]}")
                yield event

    async def _once(self, system: str, turns: list[Turn], tools: list[dict[str, Any]]) -> Reply:
        url, headers, body = self.request(system, turns, tools)
        async with self.client.stream("POST", url, headers=headers, json=body) as response:
            if response.status_code != 200:
                text = (await response.aread()).decode("utf-8", "replace")[:2000]
                if response.status_code == 500 and re.search(r"image input is not supported|vision.{0,20}not supported", text, re.I):
                    raise Rejected(response.status_code, text[:500])
                if response.status_code in RETRY_STATUS:
                    after = response.headers.get("retry-after", "")
                    raise _Retry(f"HTTP {response.status_code}: {text[:300]}", float(after) if after.isdigit() else 0)
                if response.status_code in (400, 413) and re.search(r"context|too long|token (?:count|limit)|maximum.{0,20}tokens",
                                                                    text, re.I):
                    raise ContextOverflow(text[:500])
                raise Rejected(response.status_code, text[:500])
            self.seen = Usage()
            try:
                return await self.read(self._events(response))
            except (TypeError, KeyError, AttributeError, ValueError, IndexError) as exc:
                raise _Retry(f"the reply has an unexpected form: {type(exc).__name__}: {exc}") from None

    async def ask(self, system: str, turns: list[Turn], tools: list[dict[str, Any]], budget: float | None = None) -> Reply:
        """One reply, retried while the failure can pass. `budget` is the longest time to spend, in seconds."""
        started = asyncio.get_running_loop().time()

        def left() -> float | None:
            return None if budget is None else max(0.0, budget - (asyncio.get_running_loop().time() - started))

        reason = "no attempt was made"
        for attempt in range(ATTEMPTS):
            try:
                self.seen = Usage()
                try:
                    async with asyncio.timeout(left()):
                        return await self._once(system, turns, tools)
                except BaseException:
                    self.lost += self.seen
                    raise
            except TimeoutError:
                raise ModelError("the time for this model call ran out") from None
            except ModelError:
                raise
            except Exception as exc:  # A broken stream can fail in more ways than can be listed, and none may end the task.
                reason = str(exc) or type(exc).__name__
                pause = max(getattr(exc, "after", 0.0), min(60.0, 2.0**attempt) * random.uniform(0.7, 1.3))
                rest = left()
                if attempt + 1 == ATTEMPTS or (rest is not None and rest <= pause):
                    break
                await asyncio.sleep(pause)
        raise ModelError(f"gave up after repeated failures: {reason}")


class Gemini(Model):
    def request(self, system, turns, tools):
        contents = []
        for turn in turns:
            if turn.role == "model":
                contents.append({"role": "model", "parts": turn.raw})
            elif turn.role == "tools":
                parts: list[dict[str, Any]] = []
                for r in turn.results:
                    parts.append({"functionResponse": {"id": r.call.id, "name": r.call.name, "response": {"output": r.text}}})
                for r in turn.results:
                    if r.image:
                        parts.append({"inlineData": {"mimeType": r.mime, "data": base64.b64encode(r.image).decode()}})
                if turn.text:
                    parts.append({"text": turn.text})
                contents.append({"role": "user", "parts": parts})
            else:
                contents.append({"role": "user", "parts": [{"text": turn.text}]})
        config: dict[str, Any] = {"maxOutputTokens": MAX_OUTPUT}
        if self.effort:
            config["thinkingConfig"] = {"thinkingLevel": self.effort.upper()}
        body: dict[str, Any] = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "generationConfig": config}
        if tools:
            body["tools"] = [{"functionDeclarations": [
                {"name": t["name"], "description": t["description"], "parametersJsonSchema": t["parameters"]} for t in tools]}]
        url = f"{self.base}/v1beta/models/{self.name}:streamGenerateContent?alt=sse"
        return url, {"x-goog-api-key": self.key}, body

    async def read(self, events):
        parts: list[dict[str, Any]] = []
        usage, finish = Usage(), ""
        async for event in events:
            if meta := event.get("usageMetadata"):
                usage = self.seen = _usage(meta.get("promptTokenCount"), meta.get("candidatesTokenCount"), meta.get("thoughtsTokenCount"),
                                           cached=meta.get("cachedContentTokenCount"))
            if blocked := (event.get("promptFeedback") or {}).get("blockReason"):
                raise ModelError(f"the prompt was blocked: {blocked}")
            for candidate in event.get("candidates") or []:
                finish = candidate.get("finishReason") or finish
                parts += (candidate.get("content") or {}).get("parts") or []
        if not finish:
            raise _Retry("the stream ended without a finish reason")
        if finish == "MALFORMED_FUNCTION_CALL":
            raise _Retry("the model wrote a tool call that cannot be read")
        merged: list[dict[str, Any]] = []
        for part in parts:
            # Plain text arrives in pieces. A piece with a signature must stay as it is.
            if merged and set(part) == {"text"} and set(merged[-1]) == {"text"}:
                merged[-1] = {"text": merged[-1]["text"] + part["text"]}
            else:
                merged.append(part)
        calls = []
        for number, part in enumerate(merged):
            if call := part.get("functionCall"):
                args = _object(call.get("args"))
                calls.append(Call(call.get("id") or f"call-{number}", str(call.get("name") or ""), args))
                if args is not call.get("args"):  # The API would refuse the whole conversation over a broken call.
                    merged[number] = {**part, "functionCall": {**call, "args": args}}
        text = "".join(p["text"] for p in merged if p.get("text") and not p.get("thought"))
        turn = Turn("model", text, calls, raw=merged or [{"text": "(no reply)"}])
        return Reply(turn, usage, finish == "MAX_TOKENS")


class Claude(Model):
    @staticmethod
    def _usage(counts: dict[str, int]) -> Usage:
        cached = counts.get("cache_read_input_tokens", 0)
        return Usage(counts.get("input_tokens", 0) + cached + counts.get("cache_creation_input_tokens", 0), counts.get("output_tokens", 0), cached)

    def request(self, system, turns, tools):
        mark = {"cache_control": {"type": "ephemeral"}}
        messages: list[dict[str, Any]] = []
        for turn in turns:
            if turn.role == "model":
                messages.append({"role": "assistant", "content": turn.raw})
            elif turn.role == "tools":
                content: list[dict[str, Any]] = []
                for r in turn.results:
                    inner: list[dict[str, Any]] = [{"type": "text", "text": r.text or "(no output)"}]
                    if r.image:
                        source = {"type": "base64", "media_type": r.mime, "data": base64.b64encode(r.image).decode()}
                        inner.append({"type": "image", "source": source})
                    content.append({"type": "tool_result", "tool_use_id": r.call.id, "content": inner})
                if turn.text:
                    content.append({"type": "text", "text": turn.text})
                messages.append({"role": "user", "content": content})
            else:
                messages.append({"role": "user", "content": [{"type": "text", "text": turn.text}]})
        # Claude caches only up to an explicit mark: one on the system prompt, one on each of the last two user messages.
        users = [m for m in messages if m["role"] == "user"][-2:]
        for message in users:
            message["content"][-1] = {**message["content"][-1], **mark}
        body: dict[str, Any] = {"model": self.name, "max_tokens": MAX_OUTPUT, "stream": True, "messages": messages,
                                "system": [{"type": "text", "text": system, **mark}]}
        if tools:
            body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
        if self.effort:
            body["output_config"] = {"effort": self.effort}
        return f"{self.base}/v1/messages", {"x-api-key": self.key, "anthropic-version": "2023-06-01"}, body

    async def read(self, events):
        blocks: dict[int, dict[str, Any]] = {}
        partial: dict[int, str] = {}
        counts: dict[str, int] = {}
        stop = ""
        async for event in events:
            kind, index = event.get("type"), event.get("index", 0)
            if kind == "message_start":
                counts |= {k: v for k, v in event["message"].get("usage", {}).items() if isinstance(v, int)}
                self.seen = self._usage(counts)
            elif kind == "content_block_start":
                blocks[index] = dict(event["content_block"])
            elif kind == "content_block_delta":
                delta, block = event["delta"], blocks[index]
                if delta["type"] == "input_json_delta":
                    partial[index] = partial.get(index, "") + delta["partial_json"]
                else:
                    name = {"text_delta": "text", "thinking_delta": "thinking", "signature_delta": "signature"}.get(delta["type"])
                    if name:
                        block[name] = block.get(name, "") + delta[name]
            elif kind == "message_delta":
                stop = event["delta"].get("stop_reason") or stop
                counts |= {k: v for k, v in event.get("usage", {}).items() if isinstance(v, int)}
                self.seen = self._usage(counts)
        if not stop:
            raise _Retry("the stream ended without a stop reason")
        for index, text in partial.items():
            blocks[index]["input"] = _json(text)
        for block in blocks.values():
            if block.get("type") == "tool_use":
                block["input"] = _object(block.get("input"))
        content = [b for _, b in sorted(blocks.items()) if b.get("type") != "text" or b.get("text")]
        calls = [Call(b["id"], b["name"], _object(b.get("input"))) for b in content if b.get("type") == "tool_use"]
        text = "".join(b["text"] for b in content if b.get("type") == "text")
        turn = Turn("model", text, calls, raw=content or [{"type": "text", "text": "(no reply)"}])
        return Reply(turn, self._usage(counts), stop == "max_tokens")


class OpenAI(Model):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.images = not re.search(r"gpt-oss|glm", self.name)

    def request(self, system, turns, tools):
        messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for turn in turns:
            if turn.role == "model":
                messages.append(turn.raw)
            elif turn.role == "tools":
                messages += [{"role": "tool", "tool_call_id": r.call.id, "content": r.text or "(no output)"} for r in turn.results]
                pictures = [{"type": "image_url", "image_url": {"url": f"data:{r.mime};base64,{base64.b64encode(r.image).decode()}"}}
                            for r in turn.results if r.image]
                if pictures or turn.text:
                    messages.append({"role": "user", "content": [*pictures, {"type": "text", "text": turn.text or "The image."}]})
            else:
                messages.append({"role": "user", "content": turn.text})
        body: dict[str, Any] = {"model": self.name, "messages": messages, "stream": True, "max_tokens": MAX_OUTPUT,
                                "stream_options": {"include_usage": True}}
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        if self.effort:
            body["reasoning_effort"] = self.effort
        return f"{self.base}/chat/completions", {"authorization": f"Bearer {self.key}"}, body

    async def read(self, events):
        text, finish, usage = "", "", Usage()
        building: dict[int, dict[str, str]] = {}
        async for event in events:
            if counts := event.get("usage"):
                details = counts.get("prompt_tokens_details") or {}
                usage = self.seen = _usage(counts.get("prompt_tokens"), counts.get("completion_tokens"), cached=details.get("cached_tokens"))
            for choice in event.get("choices") or []:
                finish = choice.get("finish_reason") or finish
                delta = choice.get("delta") or {}
                text += delta.get("content") or ""
                for piece in delta.get("tool_calls") or []:
                    slot = building.setdefault(piece.get("index", len(building)), {"id": "", "name": "", "arguments": ""})
                    slot["id"] = piece.get("id") or slot["id"]
                    function = piece.get("function") or {}
                    slot["name"] += function.get("name") or ""
                    given = function.get("arguments") or ""
                    slot["arguments"] += given if isinstance(given, str) else json.dumps(given)
        if not finish:
            raise _Retry("the stream ended without a finish reason")
        calls, sent = [], []
        for index, slot in sorted(building.items()):
            args = _json(slot["arguments"])
            identity = slot["id"] or f"call-{index}"
            calls.append(Call(identity, slot["name"], args))
            # Servers parse the arguments again, so a broken string must not go back into the history.
            sent.append({"id": identity, "type": "function", "function": {"name": slot["name"], "arguments": json.dumps(args)}})
        raw: dict[str, Any] = {"role": "assistant", "content": text or ("" if sent else "(no reply)")}
        if sent:
            raw["tool_calls"] = sent
        return Reply(Turn("model", text, calls, raw=raw), usage, finish == "length")


def from_env(env: dict[str, str] | None = None, client: httpx.AsyncClient | None = None) -> Model:
    """The model the evaluator declared, over the richest API it offers for that model."""
    env = dict(os.environ if env is None else env)
    name = env.get("MODEL_NAME", "")
    if not name:
        raise ModelError("MODEL_NAME is not set")
    effort = env.get("PW_EFFORT", "")
    if env.get("ANTHROPIC_BASE_URL") and "claude" in name:
        return Claude(name, env["ANTHROPIC_BASE_URL"], env.get("ANTHROPIC_API_KEY", ""), effort, client)
    if env.get("GOOGLE_GEMINI_BASE_URL"):
        return Gemini(name, env["GOOGLE_GEMINI_BASE_URL"], env.get("GEMINI_API_KEY", ""), effort, client)
    if not env.get("MODEL_BASE_URL"):
        raise ModelError("MODEL_BASE_URL is not set")
    return OpenAI(name, env["MODEL_BASE_URL"], env.get("MODEL_API_KEY", ""), effort, client)
