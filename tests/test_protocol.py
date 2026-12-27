"""A whole task over a real WebSocket on 127.0.0.1, with this test as the evaluator."""

import asyncio
import base64
import json
import subprocess

import pytest
import websockets

import harness
import taskbridge
from plumbwright import models, tools
from tests.fakes import ScriptedModel


async def evaluate(socket, root, answer=True):
    """Answers the harness's requests the way the evaluator does, and returns its last message with everything it sent."""
    seen = []
    async for frame in socket:
        message = json.loads(frame)
        seen.append(message["type"])
        if message["type"] in ("done", "error"):
            return message, seen
        if not answer:
            continue
        reply = {"type": "result", "id": message.get("id"), "ok": True}
        if message["type"] == "exec":
            done = await asyncio.to_thread(subprocess.run, ["bash", "-c", message["command"]], cwd=root, capture_output=True, text=True, timeout=30)
            reply |= {"exit_code": done.returncode, "output": done.stdout + done.stderr, "timed_out": False, "truncated": False}
        elif message["type"] == "write_file":
            with open(message["path"], "ab" if message.get("append") else "wb") as handle:
                handle.write(base64.b64decode(message["content_b64"]))
                reply["size"] = handle.tell()
        elif message["type"] == "read_file":
            reply |= {"content_b64": "", "size": 0, "truncated": False}
        else:
            continue
        await socket.send(json.dumps(reply))
    raise AssertionError("the harness closed without a done message")


@pytest.fixture
def play(tmp_path, monkeypatch):
    for name, value in {"SCRATCH": tmp_path / "s", "PW": tmp_path / "s/.pw/pw.pyz", "SEARCH": tmp_path}.items():
        monkeypatch.setattr(tools, name, str(value))
    root = tmp_path / "app"
    root.mkdir()

    def go(script, cancel=False):
        model = ScriptedModel(script)
        model.client = models.httpx.AsyncClient()
        monkeypatch.setattr(models, "from_env", lambda: model)

        async def scenario():
            async def connected(ws):
                await taskbridge._session(ws, harness.solve)

            async with websockets.serve(connected, "127.0.0.1", 0, max_size=taskbridge.MAX_FRAME) as server:
                port = server.sockets[0].getsockname()[1]
                async with websockets.connect(f"ws://127.0.0.1:{port}", max_size=taskbridge.MAX_FRAME) as socket:
                    task = {"type": "task", "instruction": f"Write {root}/hello.txt", "workdir": str(root), "limits": {"agent_timeout_sec": 600}}
                    await socket.send(json.dumps(task))
                    if cancel:
                        await asyncio.sleep(0.5)
                        await socket.send(json.dumps({"type": "cancel"}))
                    return await asyncio.wait_for(evaluate(socket, root, answer=not cancel), 30)

        return asyncio.run(scenario()), root

    return go


def test_a_task_ends_with_done_and_the_file_exists(play):
    target = "hello.txt"
    script = [[("set_outputs", {"paths": [target]}), ("write_file", {"path": target, "content": "hello"})], [("finish", {"summary": "written"})],
              [("report", {"findings": []})]]
    (last, seen), root = play(script)
    assert last == {"type": "done", "final_message": "written"}
    assert (root / target).read_text() == "hello"
    assert {"usage", "log", "exec", "write_file"} <= set(seen)


def test_cancel_is_answered_with_done(play):
    (last, _), _ = play([[("bash", {"command": "sleep 20"})]], cancel=True)
    assert last["type"] == "done"


def test_a_crash_in_the_harness_still_ends_with_done(play):
    (last, _), _ = play([KeyError("a bug")])
    assert last["type"] == "done"
