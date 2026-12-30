"""Turns project documents into plain text and splits that text into numbered clauses.

Office files are read with the standard library. PDF and DXF use whichever reader the task container has.
"""

from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

from . import units

TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm", ".yaml", ".yml", ".ifc", ".inp", ".fds", ".log"}
READABLE = TEXT_SUFFIXES | {".pdf", ".docx", ".xlsx", ".xlsm", ".dxf", ".eml"}
MAX_BYTES = 40_000_000
# Whole words only: a superseding addendum, a void ratio and an archive room are live subjects.
STALE_PATH = re.compile(r"(?<![a-z])(?:superseded|obsolete|archived|withdrawn|cancell?ed|voided"
                        r"|void(?![\W_]*(?:ratio|content|space|form|fill|volume|depth|fraction|slab|deck|test)))(?![a-z])"
                        r"|(?:^|/)(?:old|archives?|void)(?=/)", re.I)
# Only a plain declaration counts: "supersedes Rev 0" or "documents marked SUPERSEDED are not in force" is a live document talking.
STALE_TEXT = re.compile(r"\bthis (?:document|report|letter|standard|specification|section|revision|issue|edition|drawing|sheet|memo(?:randum)?) "
                        r"(?:is|was|has been) "
                        r"(?:hereby )?(?:superseded|withdrawn|cancell?ed)\b", re.I)
STALE_STAMP = re.compile(r"^\W*(?:(?:SUPERSEDED|WITHDRAWN|CANCELL?ED)\b[^a-z]{0,40}(?:by\b.*)?|VOID(?:ED)?\W*(?:(?:DO |NOT |BY |by |\d).*)?)$")
STALE_STATUS = re.compile(r"^\W*status\W+(?:superseded|replaced|withdrawn|cancell?ed|obsolete|void(?:ed)?\W*$|not (?:valid|for use|current|in force))\b"
                          r"|^\W*(?:superseded|replaced|withdrawn) by\b.{0,80}$", re.I)


class Section(NamedTuple):
    label: str
    title: str
    text: str


class Document(NamedTuple):
    path: str
    text: str
    stale: str  # Why the document looks superseded, empty when it does not.
    sections: tuple[Section, ...]


class Unreadable(ValueError):
    """The file has no text this toolkit can extract."""


def _xml(data: bytes) -> ElementTree.Element:
    if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data[:2000]:
        raise Unreadable("the XML part declares entities")
    return ElementTree.fromstring(data)


def _tag(node: ElementTree.Element) -> str:
    return node.tag.rsplit("}", 1)[-1]


def docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        root = _xml(archive.read("word/document.xml"))
    lines: list[str] = []

    def paragraph(node: ElementTree.Element) -> str:
        return "".join({"t": n.text or "", "tab": "\t", "br": "\n"}.get(_tag(n), "") for n in node.iter())

    def walk(node: ElementTree.Element) -> None:
        for child in node:
            if _tag(child) == "p":
                lines.append(paragraph(child))
            elif _tag(child) == "tr":
                cells = [" ".join(paragraph(p) for p in cell.iter() if _tag(p) == "p") for cell in child if _tag(cell) == "tc"]
                lines.append(" | ".join(cells))
            else:
                walk(child)

    walk(root)
    return "\n".join(lines)


def xlsx_sheets(data: bytes) -> dict[str, list[list[str]]]:
    """Reads the stored cell values of every sheet; a formula without a cached value reads as `=formula`."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            for item in _xml(archive.read("xl/sharedStrings.xml")):
                shared.append("".join(n.text or "" for n in item.iter() if _tag(n) == "t"))
        targets = {}
        for rel in _xml(archive.read("xl/_rels/workbook.xml.rels")):
            target = rel.get("Target", "").lstrip("/")
            targets[rel.get("Id")] = target if target.startswith("xl/") else f"xl/{target}"
        sheets: dict[str, list[list[str]]] = {}
        for sheet in _xml(archive.read("xl/workbook.xml")).iter():
            if _tag(sheet) != "sheet":
                continue
            link = next((v for k, v in sheet.attrib.items() if k.endswith("}id")), None)
            part = targets.get(link, "")
            if part not in names:
                continue
            rows: list[list[str]] = []
            for row in _xml(archive.read(part)).iter():
                if _tag(row) != "row":
                    continue
                values: list[str] = []
                for cell in row:
                    column = 0
                    for letter in re.match(r"[A-Z]*", cell.get("r", "")).group():  # type: ignore[union-attr]
                        column = column * 26 + ord(letter) - 64
                    if column > 16384:
                        raise Unreadable("a cell reference is out of range")
                    values.extend([""] * (column - 1 - len(values)))
                    parts = {_tag(n): n.text or "" for n in cell.iter() if _tag(n) in ("v", "f")}
                    value = parts.get("v", "")
                    if cell.get("t") == "s" and value.isdigit() and int(value) < len(shared):
                        value = shared[int(value)]
                    elif cell.get("t") == "inlineStr":
                        value = "".join(n.text or "" for n in cell.iter() if _tag(n) == "t")
                    elif not value and parts.get("f"):
                        value = f"={parts['f']}"
                    values.append(value)
                rows.append(values)
            sheets[sheet.get("name", part)] = rows
    return sheets


def xlsx_errors(data: bytes) -> list[str]:
    """Cells whose value is an error, and formulas that point at a deleted cell. Text that only names an error is neither."""
    found = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for part in sorted(n for n in archive.namelist() if n.startswith("xl/worksheets/") and n.endswith(".xml")):
            for cell in _xml(archive.read(part)).iter():
                if _tag(cell) != "c":
                    continue
                parts = {_tag(n): n.text or "" for n in cell if _tag(n) in ("v", "f")}
                formula = re.sub(r'"[^"]*"', "", parts.get("f", ""))
                if cell.get("t") == "e" or "#REF!" in formula:
                    found.append(f"{Path(part).stem} {cell.get('r', '')}: {'#REF!' if '#REF!' in formula else parts.get('v', '')}")
    return found


def pdf_text(data: bytes) -> str:
    try:
        import pymupdf
    except ImportError:
        pymupdf = None
    if pymupdf is not None:
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            return "\n".join(page.get_text() for page in pdf)
    if shutil.which("pdftotext"):
        done = subprocess.run(["pdftotext", "-layout", "-", "-"], input=data, capture_output=True, timeout=120, check=False)
        if done.returncode == 0:
            return done.stdout.decode("utf-8", "replace")
    try:
        import pdfplumber
    except ImportError:
        raise Unreadable("no PDF reader is installed") from None
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def dxf_text(data: bytes) -> str:
    """The text strings of a drawing: group codes 1 and 3 of its text, dimension and attribute entities."""
    lines = data.decode("utf-8", "replace").splitlines()
    found, entity = [], ""
    for code, value in zip(lines[::2], lines[1::2]):
        code = code.strip()
        if code == "0":
            entity = value.strip()
        elif code in ("1", "3") and entity in {"TEXT", "MTEXT", "ATTRIB", "ATTDEF", "DIMENSION", "MULTILEADER"}:
            found.append(re.sub(r"\\[A-Za-z][^;\\]*;|[{}]", "", value).replace("\\P", "\n").strip())
    return "\n".join(filter(None, found))


def to_text(name: str, data: bytes) -> str:
    suffix = Path(name).suffix.lower()
    try:
        if suffix == ".docx":
            return docx_text(data)
        if suffix in (".xlsx", ".xlsm"):
            return "\n".join(f"[sheet {title}]\n" + "\n".join(" | ".join(row) for row in rows)
                             for title, rows in xlsx_sheets(data).items())
        if suffix == ".pdf":
            return pdf_text(data)
        if suffix == ".dxf":
            return dxf_text(data)
    except Unreadable:
        raise
    except Exception as exc:  # A damaged input file must not stop the index.
        raise Unreadable(f"{type(exc).__name__}: {exc}") from None
    return data.decode("utf-8-sig", "replace")


LABEL = r"(?:(?-i:[A-Z]{1,3})[-.]?)?\d{1,3}(?:[-.]\d{1,4})*[A-Za-z]?(?:\([A-Za-z0-9]{1,4}\))*"
HEADING = re.compile(rf"^\s*(?:#+\s*)?(?P<kind>section|sec\.|clause|cl\.|article|art\.|para(?:graph)?\.?|part|note|item|table|§)?"
                     rf"\s*(?P<label>{LABEL}|\([a-z0-9]{{1,3}}\))(?P<end>[.):]?)(?:\s+|$)(?P<title>.*)$", re.I)


# Units with capitals as people write them. "AC", "A" and "In" at the start of a line are words.
SYMBOLS = {"kPa", "MPa", "GPa", "Pa", "kN", "MN", "N", "kW", "MW", "W", "kV", "V", "kVA", "MVA", "VA", "kWh", "MWh", "Wh", "Hz", "kHz", "J", "kJ", "MJ",
           "K", "mA", "kA", "mL", "L", "Btu", "BTU", "kcmil", "HP", "Ω"}
# Units that are also words a sentence can go on with.
WORD_UNITS = {"in", "a", "day", "days", "bar", "min", "minutes", "hours", "ton", "tons", "acre", "each", "foot", "feet", "year", "years", "mil",
              "l", "g", "s", "h", "m"}


def is_wrapped(label: str, title: str, before: str) -> bool:
    """Whether `3.5 kPa absolute.` is the rest of a sentence from the line above, and not a clause 3.5."""
    if not re.fullmatch(r"\d+\.\d+", label):
        return False
    before = before.strip()
    runs_on = bool(before) and before[-1] not in ".:;!?|" and not before.startswith("#")
    word = (re.match(r"[°%]?[A-Za-zµΩ]*(?:[/·*^-][A-Za-z0-9²³]+)*", title) or [""])[0]
    written = re.split(r"[/·*^-]", word)[0]
    is_unit = written in SYMBOLS or word[:1] in ("°", "%") or (written.islower() and (written not in WORD_UNITS or runs_on))
    if word and is_unit and units.parse_unit(word) is not None:
        return True
    return runs_on and len(before) >= 40 and title[:1].islower()


def split_sections(text: str) -> tuple[Section, ...]:
    """Numbered clauses in reading order; a clause's text runs until the next clause that is not its child."""
    lines = text.splitlines()
    heads: list[tuple[int, str, str]] = []
    parent = ""
    for number, line in enumerate(lines):
        match = HEADING.match(line)
        if not match or re.search(r"\.{5,}\s*\w*\s*$", line):
            continue  # The second case is a line of a table of contents.
        label, title, kind = match["label"], match["title"].strip(), (match["kind"] or "").lower()
        if not (kind or match["end"] or "." in label or "-" in label or label.startswith("(")):
            continue  # "12 anchors at ..." is a sentence or a table row, not clause 12.
        if re.match(r"0\d*\.\d", label):
            continue  # "0.50 x dead load" starts with a value.
        if not kind and re.match(r"^[\d.,|%x×/=<>±-]", title):
            continue  # Rows of numbers.
        if not kind and not match["end"] and is_wrapped(label, title, lines[number - 1] if number else ""):
            continue
        if kind == "table":
            label = f"table {label}"
        elif label.startswith("("):
            label = parent + label
        else:
            parent = label
        heads.append((number, label.rstrip("."), title))
    sections = []
    for index, (start, label, title) in enumerate(heads):
        end = next((h[0] for h in heads[index + 1:] if ends(h[1], label)), len(lines))
        sections.append(Section(label, title[:120], "\n".join(lines[start:end])))
    return tuple(sections)


def ends(later: str, label: str) -> bool:
    """Whether a heading closes the clause before it. Lettered items and tables sit inside a numbered clause."""
    if label[0].isdigit() and not later[0].isdigit():
        return False
    return not is_child(later, label)


def is_child(label: str, parent: str) -> bool:
    return label != parent and label.lower().startswith(parent.lower()) and label[len(parent)] in ".-(abcdefghijklmnop"


def stale_reason(path: str, text: str) -> str:
    if match := STALE_PATH.search(path):
        return f"path contains {match.group()!r}"
    for line in text[:900].splitlines()[:10]:
        if STALE_TEXT.search(line) or STALE_STAMP.match(line.strip()) or STALE_STATUS.match(line):
            return f"title block says {line.strip()[:90]!r}"
    return ""


def make_document(path: str, text: str) -> Document:
    return Document(path, text, stale_reason(path, text), split_sections(text))


def load(root: Path, skip: tuple[str, ...] = ("output", "out", "deliverables", "submission", "work", "tmp", ".pw", ".git")) -> tuple[list[Document], list[str]]:
    """Reads every document under `root`, or `root` itself when it is a file; returns them with unreadable files."""
    if root.is_file():
        if root.is_symlink() or root.suffix.lower() not in READABLE or root.stat().st_size > MAX_BYTES:
            return [], [f"{root.name}: not a text format"]
        try:
            return [make_document(root.name, to_text(root.name, root.read_bytes()))], []
        except (Unreadable, OSError, subprocess.SubprocessError) as exc:
            return [], [f"{root.name}: {exc}"]
    documents, unread = [], []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink() or not path.is_file() or relative.parts[0] in skip:
            continue
        if path.suffix.lower() not in READABLE or path.stat().st_size > MAX_BYTES:
            unread.append(f"{relative}: not a text format")
            continue
        try:
            documents.append(make_document(str(relative), to_text(path.name, path.read_bytes())))
        except (Unreadable, OSError, subprocess.SubprocessError) as exc:
            unread.append(f"{relative}: {exc}")
    return documents, unread


def read_table(name: str, data: bytes) -> list[list[str]]:
    """Rows of a CSV file, or of the workbook sheet that looks most like a register."""
    if Path(name).suffix.lower() in (".xlsx", ".xlsm"):
        sheets = xlsx_sheets(data)
        chosen = [rows for title, rows in sheets.items() if re.search(r"regist|constraint|matrix", title, re.I)]
        return max(chosen or list(sheets.values()), key=len, default=[])
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig", "replace"))))
