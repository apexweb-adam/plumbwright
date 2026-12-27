"""One test for each defect the first independent review reproduced, so none of them can come back."""

import asyncio
import io
import json
import zipfile

import pytest

import taskbridge
from plumbwright import agent, tools
from plumbwright.models import Call, ContextOverflow, ModelError, Rejected, Result, Turn
from plumbwright.toolkit import docs, gate, register, units
from tests.fakes import DiskSession, ScriptedModel
from tests.test_harness import run, say, world  # noqa: F401  (a fixture)
from tests.test_register import LETTER

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20 + b"IEND\xaeB`\x82"
LOOK = [("bash", {"command": "true"})]
BIG = [("bash", {"command": "head -c 15000 /dev/zero | tr '\\0' x"})]


def finished(out):
    return [[("set_outputs", {"paths": [out]})], [("write_file", {"path": out, "content": "a\n1\n"})], [("finish", {"summary": "ok"})]]


# The harness ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("broken", ["write_file", "exec"])
def test_a_failed_setup_does_not_end_the_task(world, broken):  # noqa: F811
    out = str(world.root / "output/a.csv")
    task, session, model = world(finished(out), PW_REVIEW="0")
    real, state = getattr(session, broken), {"left": 3}

    async def fail(*args, **kwargs):
        if state["left"]:
            state["left"] -= 1
            raise taskbridge.TaskError("disk full")
        return await real(*args, **kwargs)

    setattr(session, broken, fail)
    run(task)
    assert len(model.seen) >= 3


def test_a_cancelled_task_still_stops(world):  # noqa: F811
    task, session, _ = world([LOOK])

    async def cancel(*args, **kwargs):
        raise taskbridge.Cancelled()

    session.exec = cancel
    with pytest.raises(taskbridge.Cancelled):
        run(task)


def test_a_crash_of_the_checks_does_not_lose_the_hand_in(world, monkeypatch):  # noqa: F811
    out = str(world.root / "output/a.csv")
    task, _, model = world([*finished(out), [("finish", {"summary": "ok"})]], PW_REVIEW="0")

    async def crash(args):
        raise RuntimeError("no")

    monkeypatch.setattr(task, "inspect", crash)
    assert run(task) == "ok" and "could not run" in say(model.seen[3][1])


def test_an_unfinished_file_check_is_not_a_pass(world):  # noqa: F811
    out = str(world.root / "output/a.csv")
    task, _, model = world([*finished(out), [("finish", {"summary": "ok"})]], PW_REVIEW="0")
    real = task.shell

    async def shell(command, timeout=120):
        return (137, "Killed") if " gate " in command else await real(command, timeout)

    task.shell = shell
    assert run(task) == "ok" and "did not finish (exit code 137)" in say(model.seen[3][1])


@pytest.mark.parametrize("sheets", [3, "calc.txt", [1], [""], {"a": 1}, ["x"] * 50])
def test_a_bad_list_of_calculation_sheets_gets_a_reason(world, sheets):  # noqa: F811
    out = str(world.root / "output/a.csv")
    script = finished(out)[:2] + [[("finish", {"summary": "ok", "calc_sheets": sheets})], [("finish", {"summary": "ok"})]]
    task, _, model = world(script, PW_REVIEW="0")
    assert run(task) == "ok" and "calc_sheets must be a list" in say(model.seen[3][1])


def test_named_input_folders_come_before_the_working_directory(world, tmp_path):  # noqa: F811
    task, session, _ = world([])
    task.box = tools.Toolbox(session, [])
    for folder in ("fs/job/specs", "fs/job/drawings", "app/output", "far/away"):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "a.md").write_text("x")
    session.workdir = str(tmp_path / "app")

    def find(text):
        session.instruction = text.replace("@", str(tmp_path))
        return asyncio.run(task.find_docs()).removeprefix(str(tmp_path))

    assert find("Work in @/app. The project is in @/fs/job. Write @/app/output/a.csv.") == "/fs/job"
    assert find("Read @/fs/job/specs and @/fs/job/drawings/.") == "/fs/job"
    assert find("Read `@/fs/job/specs/a.md`.") == "/fs/job/specs"
    assert find("Write @/app/output/a.csv.") == find("Do it.") == "/app"


# The conversation -----------------------------------------------------------------------------------------------------

def test_many_overflows_over_a_long_run_do_not_end_it(world):  # noqa: F811
    task, _, model = world([x for _ in range(6) for x in (BIG, ContextOverflow("too long"))] + ["end"] * 4, PW_REVIEW="0")
    run(task)
    assert len(model.seen) == 16


def test_an_overflow_by_the_newest_output_cuts_that_output(world):  # noqa: F811
    def too_long(turns):
        if sum(len(r.text) for t in turns for r in t.results) > 5000:
            raise ContextOverflow("too long")
        return LOOK

    task, _, model = world([LOOK, BIG] + [too_long] * 6 + ["end"] * 4, PW_REVIEW="0")
    run(task)
    assert len(model.seen) > 8


def test_an_overflow_with_nothing_to_shorten_starts_again_from_a_list_of_the_work(world):  # noqa: F811
    task, _, model = world([[("bash", {"command": "echo made > a.txt"})], ContextOverflow("too long"), "end", "end", "end", "end"], PW_REVIEW="0")
    run(task)
    first = model.seen[2][1]
    assert len(first) == 1 and "echo made > a.txt" in first[0].text and "Read `" in first[0].text


def test_a_refused_image_leaves_the_conversation(world):  # noqa: F811
    (world.root / "a.png").write_bytes(PNG)
    task, _, model = world([[("view_image", {"path": "a.png"})], Rejected(400, "Invalid image"), "end", "end", "end", "end"], PW_REVIEW="0")
    run(task)
    assert model.seen[1][1][-1].results[0].image and "did not accept this image" in say(model.seen[2][1])
    assert not any(r.image for t in model.seen[2][1] for r in t.results)


def test_a_request_the_api_will_never_take_is_not_sent_again(world):  # noqa: F811
    task, _, model = world([Rejected(403, "no access")] * 3, PW_REVIEW="0")
    run(task)
    assert len(model.seen) == 1


def test_a_file_that_is_not_an_image_never_reaches_the_model(tmp_path):
    (tmp_path / "a.png").write_bytes(PNG[:20])
    box = tools.Toolbox(DiskSession(tmp_path, ""), [tools.VIEW])
    result = asyncio.run(box.run(Call("1", "view_image", {"path": "a.png"})))
    assert not result.image and "not a complete PNG" in result.text


def test_a_model_call_never_gets_more_time_than_is_left(world):  # noqa: F811
    task, session, model = world([LOOK] * 3, PW_REVIEW="0")
    given = []
    real = model.ask

    async def ask(system, turns, schemas, budget=None):
        given.append((budget, task.budget.left()))
        return await real(system, turns, schemas, budget)

    model.ask = ask
    task.budget.deadline = task.budget.deadline - task.budget.left() + 8
    task.budget.reserve = 10.0
    run(task)
    assert given and all(asked < left for asked, left in given)


def test_a_failed_handover_leaves_no_request_behind():
    model = ScriptedModel([ModelError("down")])
    box = tools.Toolbox(None, [])
    a = agent.Agent(model, "", "task", box, agent.Budget(1e12, 100, 1), closing_tool="finish", closer=None, compact_at=10, max_calls=1)
    a.turns.append(Turn("model", "x"))
    with pytest.raises(ModelError):
        asyncio.run(a.compact())
    assert [t.text for t in a.turns] == ["task", "x"]


def test_a_large_tool_catalog_is_looked_up_instead_of_declared(tmp_path):
    box = tools.Toolbox(DiskSession(tmp_path, ""), [tools.BASH])

    async def call(args):
        return f"wall {args['id']}"

    for n in range(264):
        box.add_remote({"name": f"get_item_{n}", "description": "Reads a pump" if n == 7 else "x" * 1500, "inputSchema": {"type": "object"}}, call)
    box.fold()
    assert [t["name"] for t in box.schemas] == ["bash", "find_tools", "call_tool"] and len(json.dumps(box.schemas)) < 8000

    def use(name, args):
        return asyncio.run(box.run(Call("1", name, args))).text

    assert "get_item_7" in use("find_tools", {"query": "pump"}).splitlines()[0]
    assert use("call_tool", {"name": "get_item_7", "arguments": {"id": 4}}) == "wall 4"
    assert "error" in use("call_tool", {"name": "gone", "arguments": {}}) and "error" in use("call_tool", {"name": "get_item_7"})


def test_a_short_tool_catalog_is_declared(tmp_path):
    box = tools.Toolbox(DiskSession(tmp_path, ""), [tools.BASH])
    box.add_remote({"name": "read", "inputSchema": {"type": "object"}}, None)
    box.fold()
    assert [t["name"] for t in box.schemas] == ["bash", "read"]


# The register ---------------------------------------------------------------------------------------------------------

RFI = "# RFI-112 Response\n6 March 2026.\n1. Question: may feeders use 3 percent?\n2. Answer: the voltage drop shall not exceed 2 percent.\n"


def test_a_clause_number_inside_the_file_name_is_still_a_clause():
    library = register.Library([docs.make_document("letters/RFI-112_Response.md", RFI)])
    table = [["document", "clause", "value"], ["RFI-112", "1", "3"]]
    assert [(c, t[:9]) for _, c, t in register.check(table, library).uncited] == [("2", "2. Answer")]


@pytest.mark.parametrize(("value", "unit", "good"), [
    ("50", "psi", True), ("-50", "psi", False), ("0.5", "psi", False), ("5000", "ft", False), ("5000", "psi", False),
    ("0.95", "", True), ("95", "percent", True), ("95%", "", True), ("9500", "%", False), ("-12.5", "°C", True), ("12.5", "°C", False),
    ("80", "%", True), ("0.8", "", True), ("8", "", False), ("0.001", "m", True), ("1e-3", "m", True),
])
def test_a_number_must_agree_in_sign_and_size(value, unit, good):
    text = ("# DC-1 Criteria\n1.1 Pressure at most 50 psi, efficiency 95 percent, not below −12.5 °C, factor 0.80, gap 1e-3 m.\n"
            "1.2 Other.\n1.3 More.\n")
    library = register.Library([docs.make_document("DC-1_Criteria.md", text)])
    row = {"document": "DC-1", "clause": "1.1", "value": value, "unit": unit}
    assert (register.check_row(2, row, library) == []) is good


def test_a_dash_between_two_numbers_is_not_a_minus():
    assert register.contains("from 5 -10 mm", 10) and register.contains("3-5 days", 5) and not register.contains("at -10 °C", 10)


def test_a_short_letter_still_has_its_own_clauses():
    library = register.Library([docs.make_document("TL-26_Tariff.md", "# TL-26 Tariff\n1. Energy costs 0.118 USD per kWh.\n"),
                                docs.make_document("notes.txt", "Energy costs 0.2 USD per kWh."), docs.make_document("T.csv", "item,value\nhead,31\n")])
    row = {"document": "TL-26", "clause": "7", "value": "0.118"}
    assert [f.code for f in register.check_row(2, row, library)] == ["unknown-clause"]
    assert not register.check_row(2, {**row, "clause": "1"}, library)
    assert not register.check_row(2, {"document": "notes.txt", "clause": "whole note", "value": "0.2"}, library)
    assert not register.check_row(2, {"document": "T.csv", "clause": "row 1", "value": "31"}, library)


def test_a_file_name_in_the_cell_decides():
    library = register.Library([docs.make_document(p, "Drawing index notes") for p in ("drawings/README.txt", "index/README.txt", "index/notes_old.md")])
    assert library.resolve("Notes on the index (drawings/README.txt)").path == "drawings/README.txt"


def test_a_page_reference_is_not_a_clause():
    assert register.clause_labels("page 3, clause 2.1") == ["2.1"] and register.clause_labels("sheet 4") == []


# Documents ------------------------------------------------------------------------------------------------------------

def labels(text):
    return [s.label for s in docs.split_sections(text)]


def test_a_wrapped_line_that_starts_with_a_value_is_not_a_clause():
    assert labels("2.1 The pressure in the vessel shall not exceed\n3.5 kPa absolute.\n2.2 Next.") == ["2.1", "2.2"]
    assert labels("2.1 The clear opening that is left between the bars shall be\n1.25 in minimum.\n2.2 Next.") == ["2.1", "2.2"]
    assert labels("2.1 The depth given for the trench in this section is\n1.2 times the pipe diameter.\n2.2 Next.") == ["2.1", "2.2"]
    assert labels("3.4 Compaction\n3.5 In yard areas compact to 90 percent.\n3.6 A lift that fails is reworked.") == ["3.4", "3.5", "3.6"]


@pytest.mark.parametrize(("path", "text", "stale"), [
    ("Superseding_Addendum_2.md", "", False), ("Void_Ratio_Test.pdf", "", False), ("specs/archive_room_finishes.md", "", False),
    ("Rev2_supersedes_Rev1.md", "", False), ("a.md", "# Spec\nStatus: Issued for construction, supersedes Rev 1", False),
    ("a.md", "Status: void ratio report", False), ("a.md", "# Spec\nStatus: Superseded by Rev 2", True), ("a.md", "| Status | WITHDRAWN |", True),
    ("a.md", "# Spec\nSuperseded by Rev 2 of 4 May", True), ("Spec_Rev1_VOID.pdf", "", True), ("archive/a.md", "", True), ("x/old/a.md", "", True),
    ("Spec_SUPERSEDED.md", "", True), ("superseded_docs/a.md", "", True), ("a.md", "status: not in force", True),
])
def test_only_a_document_that_is_replaced_is_stale(path, text, stale):
    assert bool(docs.stale_reason(path, text)) is stale


# Units ----------------------------------------------------------------------------------------------------------------

def test_milli_and_mega_never_mean_the_same():
    both = [(units.lookup(f"m{u}"), units.lookup(f"M{u}")) for u in ("ohm", "Wh", "W", "V", "VA", "J", "N", "Pa", "A", "L", "Hz", "var")]
    assert all(small[1] == large[1] and large[0] / small[0] == pytest.approx(1e9) for small, large in both)
    assert units.convert("5 mΩ", "ohm") == pytest.approx(0.005) and units.convert("5 MΩ", "ohm") == pytest.approx(5e6)


def test_a_failed_name_on_either_side_of_a_check_is_reported():
    for line in ("check w <= 2 W", "check 2 W >= w", "check 1 W < w"):
        steps = units.run_sheet(f"w = 3 kip + 2 ft\n{line}")
        assert not steps[1].ok and "could not be computed" in steps[1].message


def test_equal_values_in_two_units_meet_an_inclusive_limit():
    steps = units.run_sheet("check 1 ft <= 12 in\ncheck 1 ft >= 12 in\ncheck 1 ft < 12 in\ncheck 12.01 in <= 1 ft\ncheck 0.3 m <= 0.1 m * 3")
    assert [s.ok for s in steps] == [True, True, False, False, True]


# Files ----------------------------------------------------------------------------------------------------------------

def book(cell, workbook=None):
    rels = '<Relationships><Relationship Id="r1" Target="worksheets/s.xml"/></Relationships>'
    main = '<workbook xmlns:r="r"><sheets><sheet name="S" r:id="r1"/></sheets></workbook>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("xl/workbook.xml", workbook or main)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/s.xml", f"<worksheet><sheetData><row>{cell}</row></sheetData></worksheet>")
    return buffer.getvalue()


def blocking(path, data):
    return [d.message for d in gate.inspect(path, data) if d.blocking]


def test_a_damaged_file_is_a_defect_and_not_a_crash(tmp_path):
    (tmp_path / "a.xlsx").write_bytes(book("<c/>", "<workbook><sheets"))
    (tmp_path / "b.json").write_text("{oops")
    assert [d.path for d in gate.check(tmp_path, ["a.xlsx", "b.json"]) if d.blocking] == ["a.xlsx", "b.json"]


def test_only_error_cells_are_errors():
    assert not blocking("a.xlsx", book('<c r="A1" t="inlineStr"><is><t>No #REF! errors remain.</t></is></c>'))
    assert "error cells" in blocking("a.xlsx", book('<c r="A1" t="e"><f>B1/0</f><v>#DIV/0!</v></c>'))[0]
    assert "error cells" in blocking("a.xlsx", book('<c r="A1"><f>SUM(#REF!)</f></c>'))[0]


@pytest.mark.parametrize(("path", "data"), [("a.json", b'{"x": NaN}'), ("a.json", b"[Infinity]"), ("a.csv", b'a,b\n1,"open\n2,3\n')])
def test_files_a_strict_reader_refuses_do_not_pass(path, data):
    assert "does not open" in blocking(path, data)[0]


def test_a_number_a_person_writes_in_a_csv_passes():
    assert not blocking("a.csv", b'a,b\n1/2" plate,3\n"x, ""y""",4\n')


def test_the_library_still_reads_letters():
    assert [s.label for s in docs.make_document("OL-09.md", LETTER).sections] == ["OL-09", "1", "2", "3"]


def test_shorten_can_cut_the_newest_turns():
    call = Call("1", "bash", {})
    turns = [Turn("user", "t"), Turn("model", calls=[call]), Turn("tools", results=[Result(call, "x" * 5000)])]
    assert agent.shorten(turns)[1] == 0 and agent.shorten(turns, 0, 200)[1] > 4000
