"""Checks that promised deliverables exist, open in their own format and are finished."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from . import docs

PLACEHOLDER = re.compile(r"\b(?:TODO|TBD|FIXME|XXX+|lorem ipsum|to be (?:completed|determined|filled in)|"
                         r"insert (?:value|text|figure|name) here|placeholder)\b", re.I)
MAGIC = {".pdf": b"%PDF-", ".zip": b"PK", ".docx": b"PK", ".xlsx": b"PK",
         ".pptx": b"PK", ".ifc": b"ISO-10303-21"}
OFFICE_PART = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml"}
MAX_MEMBER = 200_000_000


def _refuse(name: str) -> None:
    raise ValueError(f"{name} is not a JSON number")


def _jpeg_closed(data: bytes) -> bool:
    """Whether the end marker follows the picture itself. The thumbnail in a header has an end marker of its own."""
    at = 2
    while at + 4 <= len(data) and data[at] == 0xFF:
        if data[at + 1] == 0xDA:
            return b"\xff\xd9" in data[at + 2:]
        at += 1 if data[at + 1] == 0xFF else 2 if data[at + 1] == 1 or 0xD0 <= data[at + 1] <= 0xD7 else 2 + int.from_bytes(data[at + 2:at + 4], "big")
    return False


def image_type(data: bytes) -> str:
    """The type of a complete image, by its content and not by its name; empty when it is cut off or no image."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND\xaeB`\x82" in data[-64:]:
        return "image/png"
    if data.startswith(b"\xff\xd8\xff") and _jpeg_closed(data):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and 12 < int.from_bytes(data[4:8], "little") + 8 <= len(data):
        return "image/webp"
    return ""


IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


class Defect(NamedTuple):
    path: str
    message: str
    blocking: bool


def _placeholders(path: str, text: str) -> list[Defect]:
    hits = [m.group() for m in PLACEHOLDER.finditer(text)]
    return [Defect(path, f"unfinished text: {', '.join(dict.fromkeys(hits))[:120]}", False)] if hits else []


def _spreadsheet(path: str, data: bytes) -> list[Defect]:
    sheets = docs.xlsx_sheets(data)
    cells = [(title, cell) for title, rows in sheets.items() for row in rows for cell in row if cell.strip()]
    if not cells:
        return [Defect(path, "the workbook has no values", True)]
    errors = docs.xlsx_errors(data)
    # NA() is how a chart leaves a gap, so it may be meant.
    serious = [e for e in errors if not e.endswith("#N/A")]
    defects = [Defect(path, f"{len(errors)} error cells, first {(serious or errors)[0]}", bool(serious))] if errors else []
    stale = sum(cell.startswith("=") for _, cell in cells)
    if stale:
        defects.append(Defect(path, f"{stale} formulas have no stored result and read as empty until recalculated: "
                                    "recalculate and save, unless the instructions accept bare formulas", False))
    empty = [title for title, rows in sheets.items() if not any(c.strip() for r in rows for c in r)]
    if empty:
        defects.append(Defect(path, f"empty sheets: {', '.join(empty)}", False))
    return defects + _placeholders(path, "\n".join(cell for _, cell in cells))


def inspect(path: str, data: bytes, depth: int = 0) -> list[Defect]:
    """The defects of one deliverable; archives are inspected member by member."""
    suffix = PurePosixPath(path).suffix.lower()
    if not data:
        return [Defect(path, "the file is empty", True)]
    if (magic := MAGIC.get(suffix)) and not data[:1024].lstrip().startswith(magic):
        return [Defect(path, f"the content is not {suffix[1:]}", True)]
    if suffix in IMAGES:
        return [] if image_type(data) == IMAGES[suffix] else [Defect(path, f"the content is not a complete {suffix[1:]} image", True)]
    try:
        if suffix == ".zip":
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if broken := archive.testzip():
                    return [Defect(path, f"{broken} is damaged", True)]
                members = [m for m in archive.infolist() if not m.is_dir()]
                if not members:
                    return [Defect(path, "the archive is empty", True)]
                if sum(m.file_size for m in members) > MAX_MEMBER:
                    return [Defect(path, "the archive unpacks to more than 200 MB", True)]
                found = []
                for member in members:
                    if member.filename.startswith("/") or ".." in PurePosixPath(member.filename).parts:
                        found.append(Defect(path, f"unsafe member name {member.filename}", True))
                    elif depth == 0:
                        found += inspect(f"{path}/{member.filename}", archive.read(member), depth + 1)
                return found
        if suffix in OFFICE_PART:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if OFFICE_PART[suffix] not in archive.namelist():
                    return [Defect(path, f"the file has no {OFFICE_PART[suffix]}", True)]
        if suffix == ".xlsx":
            return _spreadsheet(path, data)
        if suffix == ".json":
            json.loads(data.decode("utf-8-sig"), parse_constant=_refuse)
        elif suffix == ".csv":
            rows = [row for row in csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True) if row]
            widths = {len(row) for row in rows}
            if len(rows) < 2:
                return [Defect(path, "the table has no data rows", True)]
            if len(widths) > 1:
                return [Defect(path, f"rows have different lengths: {sorted(widths)[:6]}", True)]
        elif suffix == ".dxf":
            if b"ENTITIES" not in data or not data.rstrip().endswith(b"EOF"):
                return [Defect(path, "the drawing has no ENTITIES section or no EOF marker", True)]
        elif suffix == ".ifc" and b"END-ISO-10303-21" not in data[-200:]:
            return [Defect(path, "the model file is cut off", True)]
        if suffix in docs.READABLE - {".dxf", ".ifc"}:
            text = docs.to_text(path, data)
            if not text.strip():
                return [Defect(path, "the file has no readable text", suffix != ".pdf")]
            return _placeholders(path, text)
    except docs.Unreadable as exc:
        return [Defect(path, f"cannot be checked here: {exc}", "no PDF reader" not in str(exc))]
    except Exception as exc:  # A damaged file can fail in any reader, and one bad file must not stop the check of the others.
        return [Defect(path, f"does not open: {type(exc).__name__}: {str(exc)[:160]}", True)]
    return []


def check(root: Path, wanted: list[str]) -> list[Defect]:
    """Defects of the wanted paths under `root`; a directory stands for every file in it."""
    defects: list[Defect] = []
    for name in wanted:
        path = root / name
        if path.is_dir():
            files = [p for p in sorted(path.rglob("*")) if p.is_file() and not p.name.startswith(".")]
            if not files:
                defects.append(Defect(name, "the folder has no files", True))
        elif path.is_file():
            files = [path]
        else:
            defects.append(Defect(name, "the file does not exist", True))
            continue
        for file in files:
            shown = str(file.relative_to(root)) if file.is_relative_to(root) else str(file)
            try:
                defects += inspect(shown, file.read_bytes())
            except OSError as exc:
                defects.append(Defect(shown, f"cannot be read: {exc.strerror}", True))
    return defects
