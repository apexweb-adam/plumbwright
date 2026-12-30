import asyncio
import json

import httpx
import pytest

from plumbwright import models
from plumbwright.models import Call, Claude, Gemini, OpenAI, Result, Turn

TOOL = {"name": "bash", "description": "run", "parameters": {"type": "object", "properties": {}}}
KINDS = {"gemini": (Gemini, "gemini-4-neon"), "claude": (Claude, "claude-opus-5-5"), "openai": (OpenAI, "gpt-oss-120b")}

GEMINI = [
    {"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": "Hel"}]}}]},
    {"candidates": [{"content": {"parts": [{"text": "lo"}, {"functionCall": {"name": "bash", "args": {"command": "ls"}}, "thoughtSignature": "sig"}]},
                     "finishReason": "STOP"}],
     "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 5, "thoughtsTokenCount": 7, "cachedContentTokenCount": 60}}]
CLAUDE = [
    {"type": "message_start", "message": {"usage": {"input_tokens": 30, "cache_read_input_tokens": 60, "cache_creation_input_tokens": 10}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "hm"}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "sig"}},
    {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Hello"}},
    {"type": "content_block_start", "index": 2, "content_block": {"type": "tool_use", "id": "t1", "name": "bash", "input": {}}},
    {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": '{"command": '}},
    {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": '"ls"}'}},
    {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 12}}]
OPENAI = [
    {"choices": [{"delta": {"content": "Hel"}}]},
    {"choices": [{"delta": {"content": "lo", "tool_calls": [{"index": 0, "id": "t1", "function": {"name": "bash", "arguments": '{"comm'}}]}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'and": "ls"}'}}]}, "finish_reason": "tool_calls"}]},
    {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 12, "prompt_tokens_details": {"cached_tokens": 60}}}]
STREAMS = {"gemini": GEMINI, "claude": CLAUDE, "openai": OPENAI}


def sse(events):
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"


def make(kind, *responses, sent=None):
    queue = list(responses)

    def answer(request):
        if sent is not None:
            sent.append((str(request.url), dict(request.headers), json.loads(request.content)))
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item if isinstance(item, httpx.Response) else httpx.Response(200, text=sse(item))

    cls, name = KINDS[kind]
    return cls(name, "https://gateway.test/x", "k3y", "high", httpx.AsyncClient(transport=httpx.MockTransport(answer)))


def ask(model, turns=None, budget=None):
    return asyncio.run(model.ask("system", turns or [Turn("user", "task")], [TOOL], budget))


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    async def instant(_):
        return None
    monkeypatch.setattr(models.asyncio, "sleep", instant)


@pytest.mark.parametrize("kind", KINDS)
def test_stream_becomes_one_reply(kind):
    reply = ask(make(kind, STREAMS[kind]))
    assert reply.turn.text == "Hello"
    assert [(c.name, c.args) for c in reply.turn.calls] == [("bash", {"command": "ls"})]
    assert (reply.usage.prompt, reply.usage.output, reply.usage.cached) == (100, 12, 60)


@pytest.mark.parametrize("kind", KINDS)
def test_the_models_own_parts_go_back_unchanged(kind):
    sent = []
    model = make(kind, STREAMS[kind], STREAMS[kind], sent=sent)
    first = ask(model)
    turns = [Turn("user", "task"), first.turn, Turn("tools", "keep going", results=[Result(first.turn.calls[0], "a.txt", b"PNG")])]
    ask(model, turns)
    body = json.dumps(sent[1][2])
    assert "a.txt" in body and "keep going" in body and "UE5H" in body
    if kind != "openai":
        assert "sig" in body
    if kind == "gemini":
        assert sent[1][2]["contents"][1]["parts"][2] == GEMINI[1]["candidates"][0]["content"]["parts"][1]
    if kind == "claude":
        assert body.count("cache_control") == 3 and "temperature" not in body


def test_requests_never_carry_the_key_in_the_url_or_body():
    for kind in KINDS:
        sent = []
        ask(make(kind, STREAMS[kind], sent=sent))
        url, headers, body = sent[0]
        assert "k3y" not in url + json.dumps(body) and any("k3y" in v for v in headers.values())


@pytest.mark.parametrize("kind", KINDS)
def test_passing_failures_are_retried_and_partial_replies_dropped(kind):
    cut = STREAMS[kind][:1]
    failures = [httpx.Response(429, headers={"retry-after": "1"}), httpx.Response(503), httpx.ConnectError("reset"), cut, [{"error": {"message": "overloaded"}}]]
    reply = ask(make(kind, *failures, STREAMS[kind]))
    assert reply.turn.text == "Hello"


def test_refusals_and_overflow_are_not_retried():
    with pytest.raises(models.ModelError, match="HTTP 403"):
        ask(make("openai", httpx.Response(403, text="no")))
    with pytest.raises(models.Rejected, match="HTTP 500"):
        ask(make("openai", httpx.Response(500, text="image input is not supported - hint: provide mmproj")))
    with pytest.raises(models.ContextOverflow):
        ask(make("openai", httpx.Response(400, text="maximum context length is 131072 tokens")))


def test_gives_up_after_the_last_attempt_and_when_time_is_short():
    with pytest.raises(models.ModelError, match="gave up"):
        ask(make("gemini", *[httpx.Response(500)] * models.ATTEMPTS))
    with pytest.raises(models.ModelError):
        ask(make("gemini", *[httpx.Response(500)] * 3), budget=0.0)


def test_unreadable_arguments_reach_the_tool_as_an_error():
    events = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "t", "function": {"name": "bash", "arguments": "{oops"}}]}, "finish_reason": "tool_calls"}]}]
    call = ask(make("openai", events)).turn.calls[0]
    assert "_unreadable" in call.args


def test_choice_of_api():
    base = {"MODEL_NAME": "gemini-4-neon", "MODEL_BASE_URL": "https://g/v1", "MODEL_API_KEY": "k", "GOOGLE_GEMINI_BASE_URL": "https://g", "GEMINI_API_KEY": "k"}
    assert isinstance(models.from_env(base), Gemini)
    assert isinstance(models.from_env({"MODEL_NAME": "claude-opus-5-5", "ANTHROPIC_BASE_URL": "https://g", "MODEL_BASE_URL": "https://g/v1"}), Claude)
    assert isinstance(models.from_env({"MODEL_NAME": "glm-5.2", "MODEL_BASE_URL": "https://g/v1"}), OpenAI)
    for broken in ({}, {"MODEL_NAME": "glm-5.2"}):
        with pytest.raises(models.ModelError):
            models.from_env(broken)


def test_cost_counts_cached_tokens_at_their_own_price():
    usage = models.Usage(1_000_000, 100_000, 900_000)
    assert usage.cost("gemini-4-neon") == pytest.approx(0.1 * 3 + 0.9 * 0.15 + 0.1 * 15)
    assert usage.cost("unknown") is None
    assert Call("1", "a", {}) == Call("1", "a", {})


def test_a_reply_of_an_unexpected_form_does_not_end_the_task(monkeypatch):
    async def no_wait(_):
        pass

    monkeypatch.setattr(models.asyncio, "sleep", no_wait)

    def chunk(arguments):
        return [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "bash", "arguments": arguments}}]}}]},
                {"choices": [{"delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 5, "completion_tokens": 2}}]

    def ask(cls, name, replies):
        queue = list(replies)
        model = cls(name, "https://x.test", "k", "", httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=sse(queue.pop(0))))))
        return model, asyncio.run(model.ask("s", [models.Turn("user", "u")], []))

    _, reply = ask(models.OpenAI, "gpt-oss-120b", [chunk([1])])
    assert "_unreadable" in reply.turn.calls[0].args
    assert ask(models.OpenAI, "gpt-oss-120b", [chunk({"command": "ls"})])[1].turn.calls[0].args == {"command": "ls"}
    # A form nobody foresaw is retried, and the tokens of the lost attempt are still counted.
    lost = [{"usage": {"prompt_tokens": 7, "completion_tokens": 3}, "choices": []}, {"choices": [3]}]
    model, reply = ask(models.OpenAI, "gpt-oss-120b", [lost, chunk("{}")])
    assert reply.usage == models.Usage(5, 2) and model.lost == models.Usage(7, 3)
    meta = {"usageMetadata": {"promptTokenCount": 2000, "candidatesTokenCount": 1000}}
    model, reply = ask(models.Gemini, "gemini-helium", [
        [{**meta, "candidates": [{"finishReason": "MALFORMED_FUNCTION_CALL"}]}],
        [{**meta, "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "ok"}]}}]}]])
    assert reply.usage == model.lost == models.Usage(2000, 1000)
    _, reply = ask(models.Claude, "claude-opus-5-5", [[
        {"type": "message_start", "message": {"usage": {"input_tokens": 4}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "t", "name": "bash", "input": [1]}},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 1}}]])
    assert reply.turn.raw[0]["input"] == reply.turn.calls[0].args == {"_unreadable": "[1]"}


@pytest.mark.parametrize(("kind", "events"), [
    ("openai", [{"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": None}}]),
    ("openai", [{"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": "100", "completion_tokens": 1}}]),
    ("gemini", [{"candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
                 "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 10, "thoughtsTokenCount": None, "cachedContentTokenCount": None}}])])
def test_missing_token_counts_are_zero(kind, events):
    reply = ask(make(kind, events))
    assert reply.turn.text == "ok" and all(type(n) is int for n in (reply.usage.prompt, reply.usage.output, reply.usage.cached))


def test_any_transport_fault_is_retried():
    assert ask(make("openai", httpx.DecodingError("bad gzip"), RuntimeError("odd"), OPENAI)).turn.text == "Hello"
    with pytest.raises(models.ModelError):
        ask(make("openai", *[httpx.DecodingError("bad gzip")] * models.ATTEMPTS))
