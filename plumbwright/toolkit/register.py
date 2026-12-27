"""Checks that every row of a requirements register can be traced to the clause it cites."""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache
from typing import NamedTuple

from . import docs, units

MAX_CLAUSES, MAX_NUMBERS = 3, 8
NUMBER = re.compile(r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\.?\d)(?:[eE][-+]?\d+)?|(?<![\w.])[-+]?\.\d+")
# Codes, dates and revision marks carry digits that are names, not values.
NAMES = re.compile(r"\b(?=[\w./-]*[A-Za-z])(?=[\w./-]*\d)[A-Za-z][\w./-]*\b|\b\d{1,4}[/-]\d{1,2}[/-]\d{1,4}\b"
                   r"|\b\d+\s+CFR\b|\b(?:Rev(?:ision)?|Section|Table|Note|Item|Clause|cl|Chapter|Fig(?:ure)?)\.?\s*[\w.-]+", re.I)
COLUMNS = {
    "document": ("document", "basis_doc", "source_document", "source", "doc"),
    "clause": ("clause", "basis_clause", "section", "reference"),
    "value": ("value", "threshold_value", "threshold", "limit"),
    "unit": ("unit", "units", "uom"),
    "requirement": ("requirement", "description", "parameter", "family"),
}
WORD = re.compile(r"[a-z0-9]+")
COMMON = {"the", "of", "and", "for", "rev", "revision", "pdf", "docx", "xlsx", "md", "txt", "a", "to", "in", "project", "library"}
SPELLED = {word: str(n) for n, word in enumerate(
    ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"))}
SPELLED_WORD = re.compile(rf"\b(?:{'|'.join(SPELLED)})\b", re.I)
FRACTIONS = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
MIXED = re.compile(r"(?<![\w./])(\d+)[ -]([1357]|1[135])/(2|4|8|16)(?![\w/])")
# The first number-like name in a title: "CX-02", "29 CFR 1926.1408", "UFC 3-301-01", "23 25 16".
DOCUMENT_NUMBER = re.compile(r"\b(?:[A-Za-z]{1,6}[- ]?)?\d+[A-Za-z]?(?:(?:\s+CFR\s+|[-.]| (?!(?:19|20)\d\d\b))\d+)*\b")
YEAR = re.compile(r"(?:[A-Za-z]{1,6}[- ]?)?(?:19|20)\d\d")
# "Section 4, issue 2026-1" says where in the document, not which document.
PLACE = re.compile(r"\b(?:section|issue|sheet|chapter|volume)\s+(?!\d+(?:[-_ ]\d+){2})\d[\w-]*\b(?!\s+\d)", re.I)


class Finding(NamedTuple):
    row: int
    code: str
    message: str
    blocking: bool


class Report(NamedTuple):
    rows: int
    traced: int
    findings: tuple[Finding, ...]
    uncited: tuple[tuple[str, str, str], ...] = ()  # Document, clause and text of requirements no row cites.

    @property
    def precision(self) -> float:
        return self.traced / self.rows if self.rows else 0.0


def columns(header: list[str]) -> dict[str, int]:
    names = [re.sub(r"\W+", "_", cell.strip().lower()).strip("_") for cell in header]
    found = {}
    for field, options in COLUMNS.items():
        index = next((names.index(option) for option in options if option in names), None)
        if index is not None:
            found[field] = index
    return found


def numbers(text: str) -> list[float]:
    return [float(m.group().replace(",", "")) for m in NUMBER.finditer(NAMES.sub(" ", _plain(text)))]


@lru_cache(maxsize=4096)
def _plain(text: str) -> str:
    """`FIVE sizes` reads as `5 sizes`, `9 1/2 in` as `9.5 in`, and `kips per square foot` as `kips/ft^2`."""
    text = text.replace("−", "-")
    for sign, fraction in FRACTIONS.items():
        text = text.replace(sign, f" {fraction}")
    text = MIXED.sub(lambda m: f"{int(m[1]) + int(m[2]) / int(m[3]):g}", re.sub(r"(?<=\d)  (?=\d/\d)", " ", text))
    text = SPELLED_WORD.sub(lambda m: SPELLED[m.group().lower()], text)
    text = re.sub(r"(?:°|\bdeg(?:rees?|\.)?)\s*([CF])(?:elsius|ahrenheit)?\b", r"°\1", text)
    text = re.sub(r"\s+per\s+square\s+(?:foot|feet)\b", "/ft^2", text)
    text = re.sub(r"\s+per\s+(?=[A-Za-z])", "/", text)
    return re.sub(r"(?<=\d)(?=[A-Za-z%°])(?![eE][-+]?\d)", " ", text)


@lru_cache(maxsize=4096)
def _number_spans(text: str) -> tuple[tuple[float, int], ...]:
    """The numbers of a text with the place each one ends. The minus in `5 -10 mm` is a dash between two numbers."""
    plain = _plain(text)
    return tuple((abs(n) if re.search(r"\d\s*$", plain[:m.start()][-4:]) else n, m.end())
                 for m in NUMBER.finditer(plain) for n in [float(m.group().replace(",", ""))])


def same(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1e-12)


PERCENT = re.compile(r"\s*(?:%|percent\b|per cent\b|pct\b|percentage\b)", re.I)


def contains(text: str, value: float, kind: str = "") -> bool:
    """Whether the text states the number. `kind` is what the row gives the number: `percent`, `bare` or another unit.

    A bare 0.95 answers to `95 percent` in the text, and `95 percent` to a bare 0.95. Nothing else is converted.
    """
    def agrees(n: float, end: int) -> bool:
        plain = _plain(text)
        if PERCENT.match(plain, end):
            return kind == "bare" and same(value * 100, n)
        after = UNIT_AFTER.match(plain, end)
        return kind == "percent" and same(value, n * 100) and not (after and units.parse_unit(after[1]))

    return any(same(value, n) or agrees(n, end) for n, end in _number_spans(text))


UNIT_AFTER = re.compile(r"\s*([A-Za-z°%µ][A-Za-z°%µ²³]*(?:[·*/^-][A-Za-z²³0-9]+)*)")


def units_after(text: str, value: float) -> list[tuple[str, units.Quantity | None]]:
    """The unit that follows each occurrence of `value`, None where no unit does."""
    found = []
    for number, end in _number_spans(text):
        if same(number, value):
            match = UNIT_AFTER.match(_plain(text), end)
            found.append((match[1], units.parse_unit(match[1])) if match else ("", None))
    return found


REGULATION = r"\d{3,4}\.\d{1,4}(?:\([A-Za-z0-9]{1,4}\))+|\d{4}\.\d{1,4}|(?:\([a-z0-9]{1,4}\)){2,}"  # 1926.451(f)(6), or (f)(6) alone.
REMARK = r"(?:\(\w+\))*\s*(?:,|(?:and|or|to|through)\s+(?:\(|paragraphs?\b)|of\s+this)"  # "(f)(6) of this section" only mentions the paragraph.
KINDS = r"(?:section|sec\.?|clause|cl\.?|article|art\.?|paragraph|para\.?|chapter|appendix|annex|note|item|table|figure|fig\.?|§)\s*"


def clause_labels(cell: str) -> list[str]:
    """Clause numbers named in a register cell: `Section 3.2; Notes 4.1 and 4.2` gives three."""
    cell = re.split(r"(?<=\d):\s|(?<=\)):\s", cell, maxsplit=1)[0]
    cell = re.sub(rf"\b{KINDS}(?=\d|(?-i:[A-Z])[.-]?\d)", lambda m: f"{m.group().strip()} ", cell, flags=re.I)  # "cl.3.2"
    cell = re.sub(r"\b\d+\s+CFR\b|\b(?:pages?|pp?|pg|sheets?|sht)\b\.?\s*\d+(?:\s*(?:-|to)\s*\d+)?", " ", cell, flags=re.I)
    if re.match(r"\W*(?:[A-Za-z.]+\s+)?\d", cell):
        cell = re.sub(r"\([^()]*\b[A-Z]{2,}[ -]?\d[^()]*\)", " ", cell)  # "7 (ASCE 7-22 Section 12.12)": the clause of another document.
    cell = re.sub(r"(?<=\d)\s+(?=\([a-z0-9]{1,3}\)(?:\(|\W|$))", "", cell)
    labels = []
    for match in re.finditer(rf"(?P<table>table\s+)?(?<![\w.])(?<![A-Za-z]{{2}}-)(?P<label>{REGULATION}|{docs.LABEL})(?![\w])", cell, re.I):
        label = match["label"].rstrip(".")
        labels.append(f"table {label}" if match["table"] else label)
    return list(dict.fromkeys(labels))


def find_sections(document: docs.Document, label: str) -> list[docs.Section]:
    wanted = label.lower()
    exact = [s for s in document.sections if s.label.lower() == wanted]
    if exact:
        return exact
    bare = wanted.removeprefix("table ")
    if re.fullmatch(REGULATION, bare):
        return _paragraph(document, bare)
    # A lettered part, "3.2(b)", may only be printed inside the text of its parent.
    if part := re.fullmatch(r"(.+?)(?:\(([a-z0-9]+)\)|(?<=\d)([a-z]))", bare):
        marker = re.compile(rf"(?<![\w.])\(?{part[2] or part[3]}[).]", re.I)
        if inside := [s for s in find_sections(document, part[1]) if marker.search(s.text)]:
            return inside
    # A label that is not a heading: named with its kind, or first on its line. "8 mm" is not clause 8.
    # Of "3 Dead loads" the words tell that it is one.
    alone = r"(?=[.):|]|\s*$|(?-i:\s+(?:[A-Z][a-z]{2,}|[A-Z]{4,}|[A-Z]+-[A-Z]*\d)))" if bare.isdigit() else ""
    pattern = re.compile(rf"(?:^[\W_]*{re.escape(bare)}{alone}|{KINDS}{re.escape(bare)})(?!\w|\.\d|\s*%)", re.I)
    lines = document.text.splitlines()
    headings = {s.label.lower() for s in document.sections}
    following = re.compile(rf"^\W*(?:{KINDS})?{int(bare) + 1}[.):]?\s+(?-i:[A-Z][a-z]{{2,}}|[A-Z]{{4,}})", re.I) if bare.isdigit() else None

    def window(start: int) -> str:
        """The clause that starts on this line: up to the next heading that is not part of it."""
        end = start + 1
        while end < min(len(lines), start + (400 if bare.isdigit() else 12)):
            head = docs.HEADING.match(lines[end])
            label = head["label"].rstrip(".").lower() if head else ""
            if following and (following.match(lines[end]) or label.startswith(f"{int(bare) + 1}.") and label in headings):
                break
            if not following and label in headings and "." in label and not docs.is_child(label, bare):
                break
            end += 1
        return "\n".join(lines[start:end])

    found = []
    for i, line in enumerate(lines):
        if (match := pattern.search(line)) and not docs.is_wrapped(bare, line[match.end():].strip(), lines[i - 1] if i else ""):
            found.append(docs.Section(label, "", window(i)))
    return found


ROMAN = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv", "xv")


def _next(part: str, depth: int) -> str:
    """The paragraph after this one on its level: (f), (g); (6), (7); (i), (ii)."""
    part = part.lower()
    if part.isdigit():
        return str(int(part) + 1)
    if depth >= 2 and part in ROMAN[:-1]:
        return ROMAN[ROMAN.index(part) + 1]
    return chr(ord(part) + 1) if len(part) == 1 and part < "z" else ""


def _paragraph(document: docs.Document, label: str) -> list[docs.Section]:
    """`1926.451(f)(6)`: from the heading of the section to its paragraph `(f)`, and from there to `(6)`."""
    number, parts = label.split("(")[0], re.findall(r"\((\w+)\)", label)
    text, found = document.text, []
    heading = rf"^\W*(?:\d+\s+CFR\s+)?{re.escape(number)}(?![\w(]|\.\d)" if number else r"\A"
    for start in re.finditer(heading, text, re.M | re.I):
        at, end = start.end(), len(text)
        if number and (following := re.compile(r"^\W*\d{3,4}\.\d+\s+[A-Z]", re.M).search(text, at)):
            end = following.start()
        for depth, part in enumerate(parts):
            line = re.compile(rf"(?:^\W*|[.:—)]\s*)\({re.escape(part)}\)(?!{REMARK})", re.M | re.I).search(text, at - (depth > 0), end)
            if not line:
                break
            at = line.end()
            if (sibling := _next(part, depth)) and (
                    after := re.compile(rf"(?:^\W*|[.:—)]\s*)\({sibling}\)(?!{REMARK})", re.M | re.I).search(text, at, end)):
                end = after.start()
        else:
            found.append(docs.Section(label, "", text[at:end]))
    return found


class Library:
    """The project documents, looked up by the loose names people write in registers."""

    def __init__(self, documents: list[docs.Document]):
        self.documents = documents
        self._paths = [self._tokens(d.path) for d in documents]
        self._words = [path | self._tokens(d.text[:400]) for d, path in zip(documents, self._paths)]
        seen = Counter(word for words in self._words for word in words)
        self._weight = {word: 1.0 / count for word, count in seen.items()}

    @staticmethod
    def _tokens(text: str) -> set[str]:
        """Words of a title; `Rev 2`, `Rev2` and `Revision 2` all give the one token `rev2`."""
        text = re.sub(r"[_/]", " ", text.lower())
        text = re.sub(r"\brev(?:ision|\.)?[\s-]*(\d{1,2}|[a-z])(?![a-z0-9])", r" rev\1 ", text)
        return {w for w in WORD.findall(text) if w not in COMMON}

    @staticmethod
    def _identity(number: str) -> re.Pattern[str]:
        """Finds a document number however it is separated: `EDS-26`, `EDS_26` and `eds26` are one name, `EDS-261` is another."""
        parts = re.findall(r"[A-Za-z]+|\d+", number)
        if re.match(r"[A-Za-z]+\s", number) and len(parts) > 1 and not parts[0].isupper():
            parts = parts[1:]  # "Spec 23 25 16": the word before the number is not part of it, and in "DC 2" it is.
        end = r"(?![A-Za-z0-9])" if parts[-1].isalpha() else r"(?!\d)"
        return re.compile(r"(?<![A-Za-z0-9])" * parts[0].isalpha() + r"(?<!\d)" + r"[\W_]*(?:part[\W_]*)?".join(parts) + end, re.I)

    @staticmethod
    def _titled(document: docs.Document, number: str, identity: re.Pattern[str]) -> bool:
        """Whether the number stands alone at an edge of a line at the top, in a file not named after another number of its kind."""
        file = document.path.rsplit("/", 1)[-1]
        prefix = re.match(r"[A-Z]+", number)
        if prefix and re.search(rf"(?<![A-Za-z]){prefix.group()}[\W_]*\d", file, re.I):
            return False
        for line in document.text[:400].splitlines():
            if match := identity.search(line):
                before, after = line[:match.start()], line[match.end():]
                if not before.strip(" #*|") or before.endswith(("  ", "| ", "\t")) and re.fullmatch(r"(?:[\W_]*rev\w*[\W_]*\w*)?\W*", after, re.I):
                    return True
        return False

    def resolve(self, name: str) -> docs.Document | None:
        """The document that shares the most distinctive words with `name`, or None when the match is weak."""
        cleaned = name.strip().lower()
        if cleaned:
            named = [d for d in self.documents if d.path.lower() == cleaned] or [d for d in self.documents if d.path.lower().endswith("/" + cleaned)]
            if named:
                return min(named, key=lambda d: (bool(d.stale), len(d.path)))
        # A file name anywhere in the cell decides: "Drawings index (drawings/README.txt)".
        for file in re.findall(r"[\w./-]+\.[a-z]{2,4}\b", cleaned):
            exact = [d for d in self.documents if f"/{d.path.lower()}".endswith("/" + file.lstrip("./"))]
            if exact:
                return min(exact, key=lambda d: (bool(d.stale), len(d.path)))
        # What follows a bracket is a remark: "Spec 23 25 16 (March 2023)".
        wanted = self._tokens(re.sub(r"\([^)]*\)", " ", name)) or self._tokens(name)
        revision = {w for w in wanted if re.fullmatch(r"rev(\d{1,2}|[a-z])", w)}
        # CX-02 is not CX-01: when the title carries a number, the document must carry the same one.
        titled = re.sub(r"\([^)]*\)|\brev(?:ision|\.)?\s*\w+", " ", name, flags=re.I)
        first = next((m for m in DOCUMENT_NUMBER.finditer(PLACE.sub(" ", titled)) if not YEAR.fullmatch(m.group())), None)
        identity = self._identity(first.group()) if first else None
        named = [d for d in self.documents if not identity or identity.search(d.path)]
        # A title block names the document too, but "see CX-02" in another document does not.
        named = named or [d for d in self.documents if identity and self._titled(d, first.group(), identity)]
        ranked = []
        for document, words, path_words in zip(self.documents, self._words, self._paths):
            hits = wanted & words
            if document not in named:
                continue
            if identity:
                hits |= wanted & set(WORD.findall(first.group().lower()))
            share = len(hits) / len(wanted) if wanted else 0
            own = {w for w in path_words if re.fullmatch(r"rev(\d{1,2}|[a-z])", w)}
            if revision and own and not revision & own:
                share *= 0.6  # Another revision of the document that was named.
            score = share * sum(self._weight.get(w, 1.0) * (2 if w in path_words else 1) for w in hits)
            ranked.append((score * (0.9 if document.stale else 1), share, document))
        if not ranked:
            return None
        _, share, best = max(ranked, key=lambda item: item[0])
        return best if share >= 0.5 else None


@lru_cache(maxsize=4096)
def _body(text: str) -> str:
    """A clause without the number it starts with, which is not a value it states."""
    return re.sub(r"^\W*(?:\d+(?:[.-]\d+)+|\d+\.)(?=\s+[A-Za-z*(])", "", text)


def check_row(number: int, cells: dict[str, str], library: Library) -> list[Finding]:
    def fault(code: str, message: str, blocking: bool = True) -> Finding:
        return Finding(number, code, message, blocking)

    name, clause = cells.get("document", "").strip(), cells.get("clause", "").strip()
    value, unit = cells.get("value", "").strip(), cells.get("unit", "").strip()
    if not name or not clause:
        return [fault("no-source", "the row names no document or no clause")]
    document = library.resolve(name)
    if document is None:
        return [fault("unknown-document", f"no project document matches {name[:80]!r}")]
    findings = []
    if document.stale:
        findings.append(fault("superseded", f"{document.path} is not a live document: {document.stale}"))
    labels = clause_labels(clause)
    if not labels and (unread := re.search(r"\d+\.\d+", clause)) and document.sections:
        findings.append(fault("unknown-clause", f"no clause can be read from {clause[:60]!r} ({unread.group()})"))
    if len(labels) > MAX_CLAUSES:
        findings.append(fault("too-many-clauses", f"{len(labels)} clauses in one row, the limit is {MAX_CLAUSES}: split it"))
    sections = []
    # Tables, drawings and letters without numbered clauses: the whole file is the source.
    tabular = document.path.lower().endswith((".csv", ".xlsx", ".xlsm", ".dxf"))
    if tabular or not document.sections and not all(find_sections(document, label) for label in labels):
        sections, labels = [docs.Section(document.path, "", document.text)], []
    for label in labels:
        hits = find_sections(document, label)
        if not hits:
            findings.append(fault("unknown-clause", f"clause {label} is not in {document.path}"))
        sections.extend(hits)
    claimed = numbers(value)
    measured = units.parse_unit(unit) is not None or any(q for n in claimed for _, q in units_after(value, n))
    kind = "percent" if re.search(r"%|\bper ?cent|\bpct\b", f"{value} {unit}", re.I) else "other" if measured else "bare"
    if len(claimed) > MAX_NUMBERS:
        findings.append(fault("too-many-numbers", f"{len(claimed)} numbers in one row, the limit is {MAX_NUMBERS}: split it"))
    if not sections:
        if not labels and claimed and not any(contains(document.text, n, kind) for n in claimed):
            findings.append(fault("number-not-in-document", f"none of the numbers in {value[:60]!r} is in {document.path}"))
        return findings
    cited = "\n".join(_body(s.text) for s in sections)
    for n in claimed:
        if contains(cited, n, kind):
            findings.extend(_unit_findings(fault, cited, n, value, unit, claimed))
            continue
        elsewhere = [s.label for s in document.sections if contains(_body(s.text), n, kind)]
        if elsewhere:
            narrow = [e for e in elsewhere if not any(docs.is_child(o, e) for o in elsewhere)]
            where = ", ".join(list(dict.fromkeys(narrow))[:3])
            findings.append(fault("number-in-other-clause", f"{n:g} is not in clause {', '.join(labels)}; it is in {where}"))
        elif contains(document.text, n, kind):
            findings.append(fault("number-in-other-clause", f"{n:g} is in {document.path} but not in clause {', '.join(labels)}"))
        else:
            findings.append(fault("number-not-in-document", f"{n:g} is not in {document.path}: cite the stated value, "
                                                             "not your computed result"))
    return findings


def _unit_findings(fault, cited: str, n: float, value: str, unit: str, claimed: list[float]) -> list[Finding]:
    """Compares the unit the row gives a number with the unit printed after that number in the clause."""
    stated = [pair for pair in units_after(value, n) if pair[1]]
    if not stated and len(claimed) == 1 and (quantity := units.parse_unit(unit)):
        stated = [(unit, quantity)]
    printed = units_after(cited, n)
    if not stated or not printed or any(theirs is None for _, theirs in printed):
        return []  # A bare number may take its unit from a table heading.
    token, mine = stated[0]
    if any(mine.dim == theirs.dim and abs(mine.si / theirs.si - 1) < 1e-3 for _, theirs in printed):
        return []
    seen = ", ".join(dict.fromkeys(t for t, _ in printed))
    return [fault("unit-mismatch", f"{n:g} {token} in the row, {n:g} {seen} in the clause")]


REQUIRES = re.compile(r"\b(?:shall|must|is required|are required|not (?:be )?(?:exceed|less|more|louder|greater)|at least|no more than|minimum|maximum|"
                      r"is replaced|instead of|tightened|not accepted|not permitted)\b", re.I)
MANY = 40  # A code or a handbook has more requirements than a project uses: only shorter documents are listed.


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z]+|\d+", text.lower())


def is_header(section: docs.Section, path: str) -> bool:
    """Whether a heading only repeats the document's own number, as `RFI-112 Response` does in RFI-112_Response.md."""
    number = DOCUMENT_NUMBER.search(re.sub(r"_", " ", path.rsplit("/", 1)[-1].rsplit(".", 1)[0]))
    own = _tokens(number.group()) if number else []
    return len(own) > 1 and _tokens(f"{section.label.removeprefix('table ')} {section.title}")[:len(own)] == own


def uncited(library: Library, cited: set[tuple[str, str]]) -> tuple[tuple[str, str, str], ...]:
    """Clauses of live project documents that state a requirement and that no register row cites.

    A requirement can be satisfied in the design and still be missing from the register.
    """
    missing = []
    for document in library.documents:
        if document.stale:
            continue
        labels = {label for path, label in cited if path == document.path}
        rules = []
        printed = Counter((section.label, re.sub(r"\d+", "", section.title)) for section in document.sections)
        for section in document.sections:
            if printed[section.label, re.sub(r"\d+", "", section.title)] > 2 or is_header(section, document.path):
                continue  # A page header, not a clause.
            if any(docs.is_child(s.label, section.label) for s in document.sections):
                own = section.text.splitlines()[0] if section.text else ""  # The children speak for themselves.
            else:
                own = section.text
            if REQUIRES.search(own):
                rules.append((section.label, " ".join(own.split())[:220]))
        if len(rules) <= MANY:
            missing += [(document.path, label, text) for label, text in rules
                        if not any(label.lower() == c or docs.is_child(label.lower(), c) or docs.is_child(c, label.lower()) for c in labels)]
    return tuple(missing)


def check(table: list[list[str]], library: Library) -> Report:
    header_at = next((i for i, row in enumerate(table[:12]) if {"document", "clause"} <= columns(row).keys()), None)
    if header_at is None:
        return Report(0, 0, (Finding(0, "no-header", "no header row with a document and a clause column", True),))
    index = columns(table[header_at])
    findings: list[Finding] = []
    seen: dict[tuple[str, ...], int] = {}
    cited: set[tuple[str, str]] = set()
    total = bad = 0
    for number, row in enumerate(table[header_at + 1:], start=header_at + 2):
        if not any(cell.strip() for cell in row):
            continue
        total += 1
        cells = {field: row[at] if at < len(row) else "" for field, at in index.items()}
        found = check_row(number, cells, library)
        key = tuple(cells.get(k, "").strip().lower() for k in ("document", "clause", "value", "requirement"))
        if key in seen:
            found.append(Finding(number, "duplicate", f"repeats row {seen[key]}", False))
        seen.setdefault(key, number)
        if source := library.resolve(cells.get("document", "")):
            cited |= {(source.path, label.lower()) for label in clause_labels(cells.get("clause", ""))}
        bad += any(f.blocking for f in found)
        findings.extend(found)
    return Report(total, total - bad, tuple(findings), uncited(library, cited))
