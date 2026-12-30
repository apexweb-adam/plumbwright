import asyncio
import time

import pytest

import harness
from plumbwright import agent, prompts, tools
from plumbwright.models import Call, ContextOverflow, ModelError, Result, Turn, Usage
from tests.fakes import DiskSession, ScriptedModel

SPEC = "# DC-1 Design criteria\n1.1 Pressure shall not exceed 50 psi.\n1.2 Flow shall be at least 20 gpm.\n1.3 General.\n1.4 More.\n"


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "SCRATCH", str(tmp_path / "scratch"))
    monkeypatch.setattr(tools, "PW", str(tmp_path / "scratch/.pw/pw.pyz"))
    monkeypatch.setattr(tools, "SEARCH", str(tmp_path))
    (tmp_path / "job/docs").mkdir(parents=True)
    (tmp_path / "job/docs/DC-1_Criteria.md").write_text(SPEC)
    (tmp_path / "scratch").mkdir()
    root = tmp_path / "job"

    def start(script, seconds=3600, **env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        session = DiskSession(root, f"Read `{root}/docs` and write `{root}/output/a.csv`.", seconds)
        model = ScriptedModel(script)
        return harness.Task(session, model), session, model

    start.root = root
    return start


def run(task):
    return asyncio.run(task.run())


def say(turns):
    last = turns[-1]
    return last.text + "\n".join(r.text for r in last.results)


def test_a_hand_in_with_files_and_a_silent_checker(world):
    out = str(world.root / "output/a.csv")
    task, session, model = world([
        [("set_outputs", {"paths": [out]})], [("write_file", {"path": out, "content": "a,b\n1,2\n"})], [("finish", {"summary": "done well"})],
        [("report", {"findings": []})],
    ])
    assert run(task) == "done well"
    assert session.final_message == "done well"
    assert "DC-1_Criteria.md" in model.seen[0][1][0].text
    assert model.seen[3][2] == ["bash", "write_file", "view_image", "report"]
    assert len(session.reported) == 4 and task.budget.usage == Usage(4000, 400, 2000)


def test_missing_and_broken_outputs_come_back(world):
    out = str(world.root / "output/a.json")
    task, session, model = world([
        [("finish", {"summary": "x"})], [("set_outputs", {"paths": [out]})], [("finish", {"summary": "x"})],
        [("write_file", {"path": out, "content": "{broken"})], [("finish", {"summary": "x"})],
        [("write_file", {"path": out, "content": "{}"})], [("finish", {"summary": "fixed"})],
    ], PW_REVIEW="0")
    assert run(task) == "fixed"
    replies = [say(turns) for _, turns, _ in model.seen]
    assert "set_outputs was never called" in replies[1]
    assert "does not exist" in replies[3]
    assert "does not open" in replies[5]


def test_a_register_that_forgets_a_requirement_comes_back_once(world):
    out = str(world.root / "output/register.csv")
    row = "document,clause,requirement,value,unit\nDC-1 Design criteria,1.1,pressure,50,psi\n"
    task, _, model = world([
        [("set_outputs", {"paths": [out]})], [("write_file", {"path": out, "content": row})],
        [("finish", {"summary": "s", "register": out})], [("finish", {"summary": "s", "register": out})],
    ], PW_REVIEW="0")
    assert run(task) == "s"
    assert "1.2 Flow shall be at least 20 gpm" in say(model.seen[3][1])


def test_the_checker_cannot_open_the_designers_script_and_its_findings_go_back(world):
    out, script = str(world.root / "output/a.csv"), str(world.root / "size_it.py")
    finding = {"output": "a.csv", "claim": "2", "source": "DC-1 1.2", "expected": "20 gpm", "severity": "hard"}
    task, _, model = world([
        [("set_outputs", {"paths": [out]})], [("write_file", {"path": script, "content": "x=1"}), ("write_file", {"path": out, "content": "a\n2\n"})],
        [("finish", {"summary": "v1"})],
        [("bash", {"command": "cd .. && cat job/size_it.py"})], [("bash", {"command": f"cat {out}"})], [("report", {"findings": [finding]})],
        [("write_file", {"path": out, "content": "a\n20\n"})], [("finish", {"summary": "v2"})],
    ])
    assert run(task) == "v2"
    assert "refused: size_it.py belongs to the designer" in say(model.seen[4][1])
    assert "a\n2" in say(model.seen[5][1])
    assert "20 gpm" in say(model.seen[6][1])
    assert "size_it" not in model.seen[3][1][0].text


def test_late_first_issue_and_undeclared_outputs_are_nudged(world):
    look = [("bash", {"command": "true"})]
    out = str(world.root / "output/a.csv")
    task, session, model = world([look * 12, look, [("set_outputs", {"paths": [out]})], look * 24, look, "stop", "stop", "stop", "stop"], PW_REVIEW="0")
    run(task)
    texts = [say(turns) for _, turns, _ in model.seen]
    assert prompts.UNDECLARED in texts[1]
    assert any("No output file exists yet" in t for t in texts[2:])


def test_the_closing_note_comes_once_and_the_end_is_kept(world):
    task, session, model = world([[("bash", {"command": "true"})]] * 6, PW_REVIEW="0")
    task.budget.reserve = task.budget.left() + 100  # Already inside the closing time.
    task.budget.deadline = time.monotonic() + 700
    run(task)
    notes = [say(turns).count("Time to close") for _, turns, _ in model.seen]
    assert notes[0] == 1 and sum(notes) == 1


def test_money_stops_the_run(world):
    task, _, model = world([[("bash", {"command": "true"})]] * 50, PW_MAX_DOLLARS="0.005", PW_REVIEW="0")
    run(task)
    assert len(model.seen) < 8


def test_model_failures_end_the_run_with_an_answer(world):
    task, session, _ = world([ModelError("down")] * 5)
    assert run(task)
    assert sum("model call failed" in line for line in session.logs) == 3


def test_context_overflow_shortens_and_goes_on(world):
    big = [("bash", {"command": "head -c 15000 /dev/zero | tr '\\0' x"})]
    task, _, model = world([big, big, big, ContextOverflow("too long"), "end", "end", "end", "end"], PW_REVIEW="0")
    run(task)
    assert "older output shortened" in "".join(r.text for t in model.seen[4][1] for r in t.results)


def test_long_history_becomes_a_handover_note(world):
    task, _, model = world([[("bash", {"command": "echo a"})], "the note", "end", "end", "end", "end"], PW_COMPACT_AT="500", PW_REVIEW="0")
    run(task)
    assert model.seen[1][2] == [] and prompts.HANDOVER in say(model.seen[1][1])
    assert len(model.seen[2][1]) == 1 and "the note" in model.seen[2][1][0].text and "Read `" in model.seen[2][1][0].text


def test_a_container_without_python_still_works(world, monkeypatch):
    monkeypatch.setattr(harness.bundle, "build", lambda: b"not a program")
    out = str(world.root / "output/a.csv")
    task, _, model = world([[("set_outputs", {"paths": [out]})], [("write_file", {"path": out, "content": "a\n1\n"})], [("finish", {"summary": "ok"})],
                            [("report", {"findings": []})]])
    assert run(task) == "ok"
    assert "pw.pyz" not in model.seen[0][0]


def test_shorten_keeps_calls_and_new_results():
    call = Call("1", "bash", {})
    turns = [Turn("user", "task")] + [t for _ in range(20) for t in (Turn("model", calls=[call]), Turn("tools", results=[Result(call, "x" * 5000, b"img")]))]
    short, saved = agent.shorten(turns, 4)
    assert len(short) == len(turns) and saved > 60_000
    assert short[2].results[0].call is call and not short[2].results[0].image
    assert short[-1].results[0].text == "x" * 5000


@pytest.mark.parametrize(("name", "args", "reply"), [
    ("nope", {}, "there is no tool"), ("bash", {}, "command is missing"), ("write_file", {"path": "a"}, "content is missing"),
    ("edit_file", {"path": "f.txt", "old": "zz", "new": "y"}, "occurs 0 times"), ("view_image", {"path": "f.txt"}, "only PNG"),
    ("view_image", {"path": "gone.png"}, "error"), ("set_outputs", {"paths": []}, "at least one"), ("bash", {"_unreadable": "{x"}, "not a JSON object"),
])
def test_bad_tool_calls_get_a_reason(tmp_path, name, args, reply):
    (tmp_path / "f.txt").write_text("abc")
    box = tools.Toolbox(DiskSession(tmp_path, ""), [tools.BASH, tools.EDIT, tools.VIEW])
    assert reply in asyncio.run(box.run(Call("1", name, args))).text


def test_clip_keeps_both_ends():
    text = tools.clip("a" * 20_000 + "END", 1000)
    assert text.startswith("aaa") and text.endswith("END") and len(text) < 1200


def test_wrong_directory_output_is_blocked_at_hand_in(world):
    wrong = str(world.root / "wrong/a.csv")
    right = str(world.root / "output/a.csv")
    task, _, model = world([
        [("set_outputs", {"paths": [wrong]})],
        [("write_file", {"path": wrong, "content": "a,b\n1,2\n"})],
        [("finish", {"summary": "wrong dir"})],
        [("write_file", {"path": right, "content": "a,b\n1,2\n"})],
        [("finish", {"summary": "right dir"})],
    ], PW_REVIEW="0")
    assert run(task) == "right dir"
    assert f"{right} (named in the assignment) does not exist or is empty" in say(model.seen[3][1])


def test_checker_gets_wrap_up_nudge_before_call_limit(world):
    out = str(world.root / "output/a.csv")
    look = [("bash", {"command": "true"})]
    task, _, model = world([
        [("set_outputs", {"paths": [out]})],
        [("write_file", {"path": out, "content": "a,b\n1,2\n"})],
        [("finish", {"summary": "v1"})],
        look, look, look, [("report", {"findings": []})],
    ], PW_REVIEW_CALLS="8")
    assert run(task) == "v1"
    checker_turns = [say(turns) for _, turns, schema in model.seen if "report" in schema]
    assert any("call report now" in text for text in checker_turns)
