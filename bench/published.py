"""Measures the citation checker on real project documents.

Google's submission template (Apache-2.0) holds one published run over the 29 dev tasks: trajectories, deliverables and official
rewards. The project documents are gated, but the agent printed many of them, so their text can be put together again from the
tool outputs. Nothing from them is stored in this repository; only counts are.

    python -m bench.published PATH_TO/submission-template

1. Every published register is checked against its documents, next to the official reward of the task.
2. Rows that pass are damaged one way at a time, to measure how often each kind of damage is found.
"""

from __future__ import annotations

import io
import json
import random
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

from bench import failures
from plumbwright.toolkit import docs, register, units

SUFFIX = r"(?:pdf|docx|xlsx|md|txt|dxf|eml|xml|csv)"
MARKER = re.compile(rf"^[#=*\-]{{2,}}\s*(?:FILE:?\s*)?([\w./'-]+\.{SUFFIX})\b.{{0,60}}$", re.M)
OWN = re.compile(r"(?:^|/)(?:out|output|work|deliver\w*|submission)/|register|design_basis|task\.md|matrix")
SEED = 20261227


def stem(path: str) -> str:
    return path.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()


def listed(trajectory: dict) -> set[str]:
    """Names, without folder and ending, of the files that were there before the engineer wrote any."""
    name = re.compile(rf"[\w./-]+\.{SUFFIX}\b")
    given: set[str] = set()
    made: set[str] = set()
    for step in trajectory["steps"]:
        if step.get("source") != "agent":
            given |= {stem(n) for n in name.findall(str(step.get("message") or ""))}
        for call in step.get("tool_calls") or []:
            made |= {stem(n) for n in name.findall(json.dumps(call.get("arguments", {})).replace("\\n", " "))} - given
        for result in (step.get("observation") or {}).get("results", []):
            given |= {stem(n) for n in name.findall(str(result.get("content") or ""))} - made
    return given


def delivered(folder: Path) -> set[str]:
    """Names, without folder and ending, of the files the engineer handed in."""
    return {stem(name) for path in folder.rglob("*") if path.is_file() for name in failures.names_inside(path)}


def documents(trajectory: dict, handed_in: set[str] | frozenset[str] = frozenset()) -> list[docs.Document]:
    """The longest print of every project document found in the tool outputs of a run.

    A file counts as a project document when a listing or the assignment named it before the engineer did. A file that
    first occurs in the engineer's own command was made by the engineer.
    """
    texts: dict[str, str] = {}
    given = listed(trajectory) - handed_in

    def put(name: str, text: str) -> None:
        name = re.sub(r"^(?:\./|/?(?:filesystem|app/files)/)", "", name.strip("`'\""))
        if stem(name) not in given or OWN.search(name) and not name.startswith("/tmp/txt"):  # noqa: S108
            return
        text = re.sub(r"^\W*PAGE.*$", "", text, flags=re.M | re.I)
        text = re.sub(r"^(?:\[Heading \d\] |\d{2,}:)", "", text, flags=re.M)  # Marks of the agent's own print and of grep -n.
        if len(text) > len(texts.get(name, "")):
            texts[name] = text

    for step in trajectory["steps"]:
        commands = {c["tool_call_id"]: json.dumps(c.get("arguments", {})) for c in step.get("tool_calls") or []}
        for result in (step.get("observation") or {}).get("results", []):
            content = result.get("content")
            if not isinstance(content, str):
                continue
            parts = MARKER.split(content)
            if len(parts) > 1:
                for name, text in zip(parts[1::2], parts[2::2]):
                    put(name, text)
                continue
            command = commands.get(result.get("source_call_id"), "")
            named = set(re.findall(rf"[\w./-]+\.{SUFFIX}\b", command))
            if len(named) == 1 and len(content) > 300 and "output" not in command and "<<" not in command:
                put(named.pop(), content)
    # The same file printed under two paths, as a bare name or as a text copy, is one document with its longest text.
    merged: dict[str, str] = {}
    for name in sorted(texts, key=lambda n: (n.startswith("/tmp/"), -n.count("/"))):  # noqa: S108
        same = next((m for m in merged if stem(m) == stem(name) and (name.startswith("/tmp/") or "/" not in name)), name)  # noqa: S108
        merged[same] = max(merged.get(same, ""), texts[name], key=len)
    return [docs.make_document(name, text) for name, text in merged.items()]


def find_register(folder: Path) -> list[list[str]]:
    for path in sorted(folder.rglob("*")):
        if path.suffix == ".zip":
            with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as archive:
                for name in archive.namelist():
                    if "constraint_register" in name:
                        return docs.read_table(name, archive.read(name))
        elif path.is_file() and "constraint_register" in path.name:
            return docs.read_table(path.name, path.read_bytes())
    return []


def damage(kind: str, cells: dict[str, str], library: register.Library, chance: random.Random) -> dict[str, str] | None:
    """One wrong version of a sound row, or None when the row cannot be damaged this way."""
    document = library.resolve(cells["document"])
    values = register.numbers(cells.get("value", ""))
    if document is None:
        return None
    if kind == "wrong number":
        if not values or not register.NUMBER.fullmatch(cells["value"].strip()):
            return None
        new = values[0] * chance.choice((0.8, 0.9, 1.1, 1.25)) + (1 if values[0] == 0 else 0)
        return {**cells, "value": f"{new:.6g}"}
    if kind == "wrong clause":
        labels = {label.lower() for label in register.clause_labels(cells["clause"])}
        others = [s.label for s in document.sections if s.label.lower() not in labels and not any(
            docs.is_child(s.label.lower(), x) or docs.is_child(x, s.label.lower()) for x in labels)]
        return {**cells, "clause": chance.choice(others)} if others and labels and values else None
    if kind == "clause that does not exist":
        return {**cells, "clause": f"{chance.randint(41, 79)}.{chance.randint(11, 39)}"} if register.clause_labels(cells["clause"]) else None
    if kind == "wrong unit":
        quantity = units.parse_unit(cells.get("unit", ""))
        if not quantity or quantity.dim == units.NONE or len(values) != 1:
            return None
        printed = register.units_after("\n".join(s.text for x in register.clause_labels(cells["clause"])
                                                 for s in register.find_sections(document, x)), values[0])
        return {**cells, "unit": "kPa" if quantity.dim != units.PRESSURE else "ft"} if printed else None
    old = [d for d in library.documents if d.stale]
    return {**cells, "document": chance.choice(old).path} if old else None


def compared_with(cells: dict[str, str], library: register.Library) -> str:
    """What a row is compared with, by the rule of `register.check_row`: tables and unnumbered letters are one source as a whole."""
    document, labels = library.resolve(cells["document"]), register.clause_labels(cells["clause"])
    if document.path.lower().endswith((".csv", ".xlsx", ".xlsm", ".dxf")):
        return "whole document"
    if not document.sections and not all(register.find_sections(document, label) for label in labels):
        return "whole document"
    return "clause" if labels else "no clause read"


KINDS = ("wrong number", "wrong clause", "clause that does not exist", "wrong unit", "superseded document")


def main(root: Path) -> dict:
    rewards = {name: task["reward"] for name, task in json.loads((root / "artifacts/manifest.json").read_text())["tasks"].items()}
    chance = random.Random(SEED)
    audits, tried, caught = [], Counter(), Counter()
    for name in sorted(rewards):
        table = find_register(root / "artifacts" / name / "files")
        if not table:
            continue
        run = root / "artifacts" / name
        library = register.Library(documents(json.loads((run / "trajectory.json").read_text()), delivered(run / "files")))
        report = register.check(table, library)
        codes = Counter(f.code for f in report.findings)
        reachable = report.rows - codes["unknown-document"]
        audits.append({"task": name, "reward": rewards[name], "rows": report.rows, "rows_with_document_text": reachable, "traced": report.traced,
                       "codes": dict(codes), "uncited": len(report.uncited)})
        ways = audits[-1]["traced_by"] = Counter()
        head = next(i for i, row in enumerate(table[:12]) if {"document", "clause"} <= register.columns(row).keys())
        index = register.columns(table[head])
        blocked = {f.row for f in report.findings if f.blocking}
        for number, row in enumerate(table[head + 1:], start=head + 2):
            cells = {k: row[i] if i < len(row) else "" for k, i in index.items()}
            source = library.resolve(cells["document"])
            if number in blocked or not any(c.strip() for c in row) or source is None:
                continue
            ways[compared_with(cells, library)] += 1
            if len(source.sections) < 3:
                continue
            for kind in KINDS:
                if wrong := damage(kind, cells, library, chance):
                    tried[kind] += 1
                    caught[kind] += any(f.blocking for f in register.check_row(number, wrong, library))
    return {"audits": audits, "seeded": {k: {"tried": tried[k], "caught": caught[k]} for k in KINDS}}


if __name__ == "__main__":
    result = main(Path(sys.argv[1]))
    for audit in result["audits"]:
        print(audit)
    for kind, counts in result["seeded"].items():
        print(kind, counts)
    out = Path(__file__).parent / "results/published.json"
    out.write_text(json.dumps(result, indent=1) + "\n")
