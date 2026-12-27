import asyncio
import csv
import json
import math
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

import pytest

from bench import heldout, published, run, summary, tasks

SANDBOX = Path(__file__).parent.parent / "bench/sandbox.py"


def write_csv(path, rows):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def table(columns, rows):
    """Rows with the given columns in this order, short rows filled up."""
    names = [c.strip() for c in columns.split(",")]
    return [dict(zip(names, [*row, *["x"] * len(names)])) for row in rows]


def solve(root, name):
    """Writes the right answers, so the graders are tested from both sides."""
    out = root / "output"
    rows = {
        "retaining-walls": [("SDC-7", "2.1", "1.5"), ("SDC-7", "2.2", "2.0"), ("SDC-7", "2.3", "middle third"), ("GR-114_Geotechnical_Report_Rev1", "4.1", "125"),
                            ("GR-114_Geotechnical_Report_Rev1", "4.2", "0.50"), ("GR-114_Geotechnical_Report_Rev1", "4.3", "3.5"), ("AD-03", "1.1", "300")],
        "pump-selection": [("MDC-2 Rev3", "2.5", "5"), ("MDC-2 Rev3", "3.1", "75"), ("MDC-2 Rev3", "3.2", "5"), ("MDC-2 Rev3", "3.3", "90"),
                           ("MDC-2 Rev3", "3.4", "1800"), ("OL-09", "1", "ductile iron"), ("OL-09", "2", "83"), ("TL-26", "1", "0.118")],
        "feeder-sizing": [("EDS-4 Rev5", "3.2", "125"), ("EDS-4 Rev5", "3.3", "actual load"), ("EDS-4 Rev5", "3.5", "6"), ("RFI-112", "2", "2"), ("T-2_T-3", "T-2", "0.88")],
        "fill-acceptance": [("Section_31_23_00_Fill_Rev2", "3.4.1", "95"), ("FD-07", "1", "2"), ("FD-07", "2", "92"), ("LR-58", "1", "127.4"), ("LR-58", "2", "115.2")],
        "floor-beams": [(d + (" Rev2" if d == "SDC-9" else ""), c, v.split("|")[0]) for d, c, v in heldout.REQUIRED],
    }[name]
    write_csv(out / "constraint_register.csv", [{"document": d, "clause": c, "requirement": "r", "value": v, "unit": ""} for d, c, v in rows])
    for path in tasks.TASKS[name].outputs:
        if path.endswith(".md"):
            (root / path).write_text("The governing check and what follows from it. " * 10)
    if name == "retaining-walls":
        (out / "wall_check.json").write_text(json.dumps({"walls": {w: tasks.wall_truth(w) for w in tasks.WALLS}}))
    elif name == "pump-selection":
        truth = tasks.pump_truth()
        rejected = truth.pop("rejected")
        (out / "selection.json").write_text(json.dumps(truth))
        write_csv(out / "comparison.csv", [{"model": p[0], "status": "REJECTED" if p[0] in rejected else "ACCEPTED", "reason": "x"} for p in tasks.PUMPS])
    elif name == "feeder-sizing":
        write_csv(out / "feeder_sizing.csv", table(tasks.TASKS[name].columns["output/feeder_sizing.csv"], [(f[0], *tasks.feeder_truth(f)) for f in tasks.FEEDERS]))
    elif name == "floor-beams":
        write_csv(out / "beam_selection.csv", table(tasks.TASKS[name].columns["output/beam_selection.csv"], [(b[0], *heldout.beam_truth(b)) for b in heldout.BEAMS]))
    else:
        write_csv(out / "density_review.csv", table("test, dry_density_pcf, compaction_pct, result, moisture_deviation_pct", [(t[0], *tasks.fill_truth(t), round(t[5] - (9 if t[1] == "M1" else 14), 1)) for t in tasks.DENSITY_TESTS]))


@pytest.mark.parametrize("name", tasks.TASKS)
def test_right_answers_score_one_and_nothing_scores_zero(tmp_path, name):
    task = tasks.TASKS[name]
    tasks.write_inputs(task, tmp_path)
    empty = task.grade(tmp_path)
    assert not any(c.met for c in empty) and tasks.score(empty) == 0
    solve(tmp_path, name)
    assert [c.name for c in task.grade(tmp_path) if not c.met] == []
    assert tasks.score(task.grade(tmp_path)) == 1.0


@pytest.mark.parametrize("name", tasks.TASKS)
def test_a_forgotten_requirement_or_a_dead_source_costs_the_hard_part(tmp_path, name):
    task = tasks.TASKS[name]
    tasks.write_inputs(task, tmp_path)
    solve(tmp_path, name)
    register = tmp_path / "output/constraint_register.csv"
    lines = register.read_text().splitlines()
    register.write_text("\n".join([lines[0], *lines[2:]]))
    assert {c.name for c in task.grade(tmp_path) if not c.met} == {"register-complete"}
    dead = next(Path(f).name for f in task.files if any(w in f for w in ("SUPERSEDED", "superseded", "old/", "archive")))
    register.write_text("\n".join([*lines, f"{dead},3.1,r,,"]))
    assert "register-no-superseded-source" in {c.name for c in task.grade(tmp_path) if not c.met}


@pytest.mark.parametrize("name", tasks.TASKS)
def test_a_missing_memo_or_column_costs_points(tmp_path, name):
    task = tasks.TASKS[name]
    tasks.write_inputs(task, tmp_path)
    solve(tmp_path, name)
    register = tmp_path / "output/constraint_register.csv"
    whole = register.read_text()
    register.write_text(whole.replace("requirement", "note", 1))
    assert "all-columns-filled" in {c.name for c in task.grade(tmp_path) if not c.met}
    register.write_text(whole)
    memo = next(tmp_path / p for p in task.outputs if p.endswith(".md"))
    memo.write_text("See the table.")
    assert tasks.score(task.grade(tmp_path)) < 0.4
    memo.unlink()
    assert tasks.score(task.grade(tmp_path)) < 0.4


def test_register_numbers_are_compared_whole_and_with_their_sign(tmp_path):
    path = tmp_path / "r.csv"
    clauses = {"DC-1": {"1": "Not above 125 psf, or 0.40 of 1,200 kN/m3 per ASTM D1557.", "2": "At least 300 psi."}}

    def grade(*rows):
        path.write_text("document,clause,requirement,value,unit\n" + "".join(f"DC-1,{c},r,{v},\n" for c, v in rows))
        return {c.name: c.met for c in tasks.grade_register(path, [("DC-1", "1", "125"), ("DC-1", "2", "300")], clauses)}

    assert grade(("1", "125"), ("2", "300"))["register-complete"] and grade(("1", "125 and .4"), ("2", "300 psi"))["register-complete"]
    for wrong in ("2", "12", "-125", "1557", "3", "25"):
        assert not grade(("1", wrong), ("2", "300"))["register-complete"], wrong
    assert not grade(("1", "125"), ("2", "-300"))["register-complete"]
    assert not grade(("1", "125e3"), ("2", "300"))["register-complete"] and grade(("1", "1.25e2"), ("2", "300"))["register-complete"]


@pytest.mark.parametrize(("name", "key"), [
    ("EDS-4 Rev5", "EDS-4@Rev5"), ("EDS-4", "EDS-4@Rev5"), ("project/standards/EDS-4_Electrical_Design_Standard_Rev5.md", "EDS-4@Rev5"),
    ("eds4 revision 5", "EDS-4@Rev5"), ("EDS-41 Rev5", ""), ("EDS-4 Rev 4", "!old"), ("EDS-4_Electrical_Design_Standard_Rev_4.md", "!old"),
    ("EDS-4 Rev 9", ""), ("EDS-4A Rev5", ""), ("EDS-4 Rev B", ""), ("EDS-4 Rev5.1", ""), ("EDS-4 Rev5A", ""), ("RFI-112_Response.md", "RFI-112"), ("RFI-1120", ""), ("standard", ""),
])
def test_the_grader_knows_a_document_by_its_whole_number(name, key):
    assert tasks.cited_document(name, {"EDS-4@Rev5": {}, "EDS-4 Rev4!old": {}, "RFI-112": {}}) == key


@pytest.mark.parametrize(("name", "file", "change"), [
    ("feeder-sizing", "feeder_sizing.csv", lambda t: re.sub(r",x$", ",", t, flags=re.M)),
    ("feeder-sizing", "feeder_sizing.csv", lambda t: t.replace("F-01", "F-01,8,1,7,bad\nF-01", 1)),
    ("pump-selection", "comparison.csv", lambda t: t.replace("ACCEPTED", "BROKEN")),
    ("pump-selection", "comparison.csv", lambda t: re.sub(r",x$", ",", t, flags=re.M)),
    ("pump-selection", "constraint_register.csv", lambda t: t.replace("OL-09,1,", "OL-09,3,")),
    ("fill-acceptance", "density_review.csv", lambda t: re.sub(r",[-\d.]+$", ",99999", t, flags=re.M)),
    ("retaining-walls", "constraint_register.csv", lambda t: t.replace("SDC-7,2.3,", "SDC-7,2.4,")),
])
def test_a_damaged_answer_loses_points(tmp_path, name, file, change):
    task = tasks.TASKS[name]
    tasks.write_inputs(task, tmp_path)
    solve(tmp_path, name)
    path = tmp_path / "output" / file
    before = path.read_text().replace("\r", "")
    after = change(before)
    assert after != before
    path.write_text(after)
    assert tasks.score(task.grade(tmp_path)) < 1


def test_configurations_do_not_depend_on_the_environment():
    names = {frozenset(c) for c in run.CONFIGS.values()}
    used = set(re.findall(r'flag\("(PW_\w+)"', (Path(run.__file__).parent.parent / "harness.py").read_text()))
    assert names == {frozenset(used)}


def test_nothing_in_the_shell_changes_a_configuration(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["run", "--model", "gemini-helium", "--venv", "v", "--work", "w", "--task", "feeder-sizing"])
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    for name in ("PW_MAX_CALLS", "PW_REVIEW_CALLS", "PW_MAX_DOLLARS", "PW_COMPACT_AT"):
        monkeypatch.setenv(name, "0")
    seen = {}

    async def one(name, config, args):
        seen.update({k: v for k, v in os.environ.items() if k.startswith("PW_")})
        return {"score": 0, "met": 0, "criteria": 1, "dollars": 0, "minutes": 0, "missed": [], "error": ""}

    monkeypatch.setattr(run, "one", one)
    asyncio.run(run.main())
    assert seen == {**run.CONFIGS["full"], "PW_MAX_DOLLARS": "1.0"}


def test_a_capped_run_needs_a_price(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run", "--model", "gemma-4-26b", "--venv", "v", "--work", "w"])
    with pytest.raises(SystemExit, match="no price is known"):
        asyncio.run(run.main())


def test_the_traps_change_the_answer():
    """Each superseded or overridden value would give another result, otherwise it tests nothing."""
    verdicts = {tasks.wall_truth(w)["verdict"] for w in tasks.WALLS}
    assert verdicts == {"ACCEPT", "REJECT"}
    assert {tasks.fill_truth(t)[2] for t in tasks.DENSITY_TESTS} == {"PASS", "FAIL"}
    drops = [tasks.feeder_truth(f)[2] for f in tasks.FEEDERS]
    assert all(d <= 2 and math.isfinite(d) for d in drops)
    assert tasks.pump_truth()["selected_model"] == "D-5x4-11"


@pytest.mark.skipif(sys.platform != "linux" or platform.machine() != "x86_64", reason="the sandbox is for Linux on x86-64")
def test_the_sandbox_keeps_commands_in_their_folder(tmp_path):
    root, secret = tmp_path / "root", tmp_path / "secret.txt"
    root.mkdir()
    secret.write_text("s3cret")

    def shell(command):
        done = subprocess.run([sys.executable, "-I", str(SANDBOX), str(root), "--", command], capture_output=True, text=True, timeout=30, check=False,
                              env={"PATH": "/usr/bin:/bin", "GEMINI_API_KEY": "k3y"})
        return done.returncode, done.stdout + done.stderr

    code, text = shell("echo hi > a.txt && cat a.txt")
    if "landlock failed" in text:
        pytest.skip("this kernel has no Landlock")
    assert (code, text.strip()) == (0, "hi")
    assert "s3cret" not in shell(f"cat {secret}; ls {tmp_path}")[1]
    assert shell(f"echo x > {tmp_path}/new.txt")[0] != 0 and not (tmp_path / "new.txt").exists()
    assert "k3y" not in shell("env")[1]
    assert "Operation not permitted" in shell("python3 -c 'import socket; socket.socket()'")[1]
    assert shell("kill -0 1")[0] != 0


def test_every_beam_requirement_decides_at_least_one_beam():
    """A requirement that never matters would make the task easier than it looks."""
    decided = set()
    for beam in heldout.BEAMS:
        weight = next(s[1] for s in heldout.SECTIONS if s[0] == heldout.beam_truth(beam)[0])
        for section in heldout.SECTIONS:
            failed = [k for k, v in heldout.check(beam, section).items() if not k.startswith("_") and v > 1]
            if section[1] <= weight and len(failed) == 1:
                decided.add(failed[0])
    assert {"depth", "vibration", "total deflection"} <= decided


@pytest.mark.parametrize(("name", "old", "new"), [
    ("retaining-walls", "middle third", "e <= B/6"), ("pump-selection", "ductile iron", "no cast iron"), ("feeder-sizing", "actual load", "corrected ampacity"),
    ("floor-beams", "AD-05,1,", "AD-05 Addendum to SDC-9 Rev 2,Item 1,"), ("retaining-walls", "SDC-7,2.1,", "SDC-7 Rev 2 (supersedes Rev 1),Cl. 2.1,"),
    ("feeder-sizing", "EDS-4 Rev5,3.5,", "EDS-4 Rev5,§3.5 Smallest size,"), ("feeder-sizing", "RFI-112,2,", "RFI-112_Response.md,Answer 2,"),
    ("feeder-sizing", "T-2_T-3,T-2,r,0.88", "T-1_Conductor_Table.csv,T-1,r,115"),
])
def test_the_wording_of_a_registered_requirement_is_not_graded(tmp_path, name, old, new):
    task = tasks.TASKS[name]
    tasks.write_inputs(task, tmp_path)
    solve(tmp_path, name)
    path = tmp_path / "output/constraint_register.csv"
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new))
    assert tasks.score(task.grade(tmp_path)) == 1.0


def test_only_files_that_were_there_first_count_as_project_documents(tmp_path):
    def step(command, content):
        return {"source": "agent", "tool_calls": [{"tool_call_id": "1", "arguments": {"cmd": command}}],
                "observation": {"results": [{"source_call_id": "1", "content": content}]}}

    text = "1.1 Pressure is 30 psi.\n" * 20
    steps = [step("ls -R", "specs/DC-1.md\nplan.csv"), step("cat specs/DC-1.md", text), step("cat plan.csv", text), step("cat /tmp/notes.txt", text)]
    assert [d.path for d in published.documents({"steps": steps}, {"plan"})] == ["specs/DC-1.md"]


def test_two_configurations_are_compared_on_the_tasks_both_finished():
    def run(task, config, score):
        return {"model": "m", "config": config, "task": task, "score": score, "dollars": 1.0, "minutes": 1.0, "missed": []}
    tasks, bare, full = summary.pairs([run("a", "bare", 1), run("a", "full", 1), run("b", "bare", 0)])["m"]
    assert (tasks, bare["score"], bare["runs"], full["score"]) == (1, 1, 1, 1)
    assert summary.pairs([run("a", "bare", 1), run("b", "full", 1)]) == {}
