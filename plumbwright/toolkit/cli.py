"""Command line of the toolkit: `python3 pw.pyz <command>`."""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

from . import docs, gate, register, units


def _library(root: str) -> tuple[list[docs.Document], list[str]]:
    base = Path(root)
    if not (base.is_dir() or base.is_file()):
        raise SystemExit(f"{root} is not a file or folder")
    return docs.load(base)


def cmd_index(args: argparse.Namespace) -> int:
    documents, unread = _library(args.docs)
    for d in documents:
        note = f"  NOT LIVE ({d.stale})" if d.stale else ""
        print(f"{d.path}  [{len(d.text)} chars, {len(d.sections)} clauses]{note}")
    for line in unread:
        print(f"unread: {line}")
    print(f"{len(documents)} documents read, {sum(bool(d.stale) for d in documents)} not live, {len(unread)} unread")
    return 0


def cmd_find(args: argparse.Namespace) -> int:
    documents, _ = _library(args.docs)
    try:
        pattern = re.compile(args.pattern, re.I)
    except re.error as exc:
        raise SystemExit(f"bad pattern: {exc}") from None
    shown = 0
    for d in documents:
        clause = ""
        labels = {s.text.splitlines()[0]: s.label for s in d.sections if s.text}
        for line in d.text.splitlines():
            clause = labels.get(line, clause)
            if pattern.search(line):
                shown += 1
                if shown <= args.limit:
                    print(f"{d.path} | clause {clause or '-'}{' | NOT LIVE' if d.stale else ''} | {line.strip()[:300]}")
    print(f"{shown} matches")
    return 0 if shown else 1


def cmd_clause(args: argparse.Namespace) -> int:
    documents, _ = _library(args.docs)
    document = register.Library(documents).resolve(args.document)
    if document is None:
        raise SystemExit(f"no document matches {args.document!r}")
    sections = register.find_sections(document, args.label)
    print(f"{document.path}{'  NOT LIVE: ' + document.stale if document.stale else ''}")
    for section in sections[:3]:
        print(section.text[:6000])
    if not sections:
        print(f"no clause {args.label}; clauses: {', '.join(s.label for s in document.sections)[:1500]}")
    return 0 if sections else 1


def cmd_cite(args: argparse.Namespace) -> int:
    documents, _ = _library(args.docs)
    path = Path(args.register)
    if not path.is_file():
        raise SystemExit(f"{path} does not exist")
    report = register.check(docs.read_table(path.name, path.read_bytes()), register.Library(documents))
    blocking = [f for f in report.findings if f.blocking]
    for finding in report.findings[: args.limit]:
        print(f"row {finding.row}: {finding.code}: {finding.message}")
    if len(report.findings) > args.limit:
        print(f"and {len(report.findings) - args.limit} more: {dict(Counter(f.code for f in report.findings))}")
    if report.uncited:
        print(f"{len(report.uncited)} clauses state a requirement that no row cites. Add a row for each one your work had to meet:")
        for path, label, text in report.uncited[: args.limit]:
            print(f"  {path} {label}: {text}")
    print(f"{report.traced} of {report.rows} rows trace to their clause ({report.precision:.0%})")
    return 1 if blocking or report.uncited else 0


def cmd_units(args: argparse.Namespace) -> int:
    try:
        if args.to:
            print(f"{units.convert(args.expression, args.to):.8g} {args.to}")
        else:
            print(units.evaluate(args.expression))
    except units.UnitError as exc:
        print(f"unit error: {exc}")
        return 1
    return 0


def cmd_calc(args: argparse.Namespace) -> int:
    text = sys.stdin.read() if args.sheet == "-" else Path(args.sheet).read_text(encoding="utf-8")
    steps = units.run_sheet(text)
    for step in steps:
        print(f"{'ok  ' if step.ok else 'FAIL'} {step.line}: {step.text}  =>  {step.message}")
    failed = sum(not s.ok for s in steps)
    print(f"{len(steps) - failed} of {len(steps)} lines hold")
    return 1 if failed or not steps else 0


def cmd_gate(args: argparse.Namespace) -> int:
    defects = gate.check(Path(args.root), args.paths)
    for defect in defects:
        print(f"{'DEFECT' if defect.blocking else 'note'}: {defect.path}: {defect.message}")
    blocking = sum(d.blocking for d in defects)
    print(f"{blocking} blocking defects")
    return 1 if blocking else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pw", description="Traces engineering deliverables to their source documents.")
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name: str, run, about: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=about)
        sub.set_defaults(run=run)
        return sub

    sub = command("index", cmd_index, "list the documents, and which are superseded")
    sub.add_argument("--docs", default=".")
    sub = command("find", cmd_find, "search every document; shows file and clause")
    sub.add_argument("pattern")
    sub.add_argument("--docs", default=".")
    sub.add_argument("--limit", type=int, default=40)
    sub = command("clause", cmd_clause, "print one clause of one document")
    sub.add_argument("document")
    sub.add_argument("label")
    sub.add_argument("--docs", default=".")
    sub = command("cite", cmd_cite, "check a requirements register against the documents")
    sub.add_argument("register")
    sub.add_argument("--docs", default=".")
    sub.add_argument("--limit", type=int, default=60)
    sub = command("units", cmd_units, "evaluate or convert a quantity")
    sub.add_argument("expression")
    sub.add_argument("--to")
    sub = command("calc", cmd_calc, "re-compute a calculation sheet with units")
    sub.add_argument("sheet")
    sub = command("gate", cmd_gate, "check that deliverables exist, open and are finished")
    sub.add_argument("paths", nargs="+")
    sub.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    return args.run(args)
