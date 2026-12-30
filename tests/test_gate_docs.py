import io
import subprocess
import sys
import zipfile

import pytest

from plumbwright.toolkit import bundle, docs, gate

openpyxl = pytest.importorskip("openpyxl")


def workbook(**sheets):
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def archive(**members):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in members.items():
            z.writestr(name.replace("__", "."), data)
    return buffer.getvalue()


def blocking(path, data):
    return [d.message for d in gate.inspect(path, data) if d.blocking]


@pytest.mark.parametrize(("path", "data", "word"), [
    ("a.json", b"", "empty"), ("a.json", b"{oops", "does not open"), ("a.csv", b"a,b\n", "no data rows"), ("a.csv", b"a,b\n1\n", "different lengths"),
    ("a.pdf", b"hello", "not pdf"), ("a.xlsx", b"PKnope", "does not open"), ("a.zip", b"PK\x05\x06" + b"\0" * 18, "archive is empty"),
    ("a.dxf", b"0\nSECTION\n", "ENTITIES"), ("a.ifc", b"ISO-10303-21;\nHEADER;", "cut off"), ("a.docx", archive(x__txt="hi"), "no word/document.xml"),
    ("a.zip", archive(x__json="{oops"), "does not open"), ("a.md", b"  \n", "no readable text"),
])
def test_broken_files_block(path, data, word):
    assert word in " ".join(blocking(path, data))


def test_sound_files_pass():
    assert blocking("a.json", b"[1]") == [] == blocking("a.csv", b"a,b\n1,2\n")
    assert blocking("a.xlsx", workbook(Loads=[["load", 3.5]])) == []
    assert blocking("a.zip", archive(x__csv="a\n1\n", y__md="# Memo\nFine.")) == []


def test_error_cells_block_and_bare_formulas_are_a_note():
    assert "error cells" in blocking("a.xlsx", workbook(S=[["#REF!", 1]]))[0]
    notes = gate.inspect("a.xlsx", workbook(S=[[1, "=A1*2"]]))
    assert [d.blocking for d in notes] == [False] and "no stored result" in notes[0].message


def test_unfinished_text_is_a_note():
    found = gate.inspect("memo.md", b"The load is TBD.")
    assert found and not found[0].blocking


def test_unsafe_member_names_block():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("../evil.txt", "x")
    assert "unsafe member" in blocking("a.zip", buffer.getvalue())[0]


def test_xlsx_text_agrees_with_openpyxl():
    rows = [["mark", None, "load"], ["B1", None, 12.5], [None, "é", True]]
    read = docs.xlsx_sheets(workbook(Beams=rows))["Beams"]
    assert read[0] == ["mark", "", "load"] and read[1][2] == "12.5" and read[2][1] == "é"


def test_docx_paragraphs_and_tables():
    docx = pytest.importorskip("docx")
    book = docx.Document()
    book.add_paragraph("3.1 Loads shall not exceed 40 psf.")
    table = book.add_table(1, 2)
    table.cell(0, 0).text, table.cell(0, 1).text = "V", "115 mph"
    buffer = io.BytesIO()
    book.save(buffer)
    text = docs.to_text("a.docx", buffer.getvalue())
    assert "3.1 Loads shall not exceed 40 psf." in text and "V | 115 mph" in text


def test_pdf_and_dxf_text():
    pymupdf, ezdxf = pytest.importorskip("pymupdf"), pytest.importorskip("ezdxf")
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "4.2 Slope 2 percent")
    assert "4.2 Slope 2 percent" in docs.to_text("a.pdf", pdf.tobytes())
    drawing = ezdxf.new()
    drawing.modelspace().add_text("PANEL S01 t=8")
    stream = io.StringIO()
    drawing.write(stream)
    data = stream.getvalue().encode()
    assert "PANEL S01 t=8" in docs.to_text("a.dxf", data) and blocking("a.dxf", data) == []


def test_entity_bombs_are_refused():
    bomb = b'<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
    with pytest.raises(docs.Unreadable):
        docs.to_text("a.docx", archive(**{"word/document__xml": bomb}))


def test_sections_skip_tables_of_numbers_and_keep_lettered_parts():
    text = "1. Scope\nText.\n1.1 Limits\n12 anchors at 3 ft\n3.5 4.0 5.0\n(a) first\n(b) second\nEC-01 Energy cost\n2. Next\n0.50 x load"
    labels = [s.label for s in docs.split_sections(text)]
    assert labels == ["1", "1.1", "1.1(a)", "1.1(b)", "EC-01", "2"]
    first = docs.split_sections(text)[1]
    assert "second" in first.text and "EC-01" in first.text and "Next" not in first.text


def test_bundle_is_reproducible_and_runs_alone(tmp_path):
    assert bundle.build() == bundle.build()
    tool = tmp_path / "pw.pyz"
    tool.write_bytes(bundle.build())
    (tmp_path / "a.csv").write_text("a\n1\n")

    def pw(*args):
        return subprocess.run([sys.executable, "-I", str(tool), *args], cwd=tmp_path, capture_output=True, text=True, timeout=20)

    assert pw("units", "3 ksf", "--to", "psf").stdout.strip() == "3000 psf"
    assert pw("gate", "a.csv").returncode == 0 and pw("gate", "none.csv").returncode == 1
    assert "1 documents read" in pw("index").stdout
    (tmp_path / "note.md").write_text("1.1 Ground snow load is 45 psf.\n")
    assert "45 psf" in pw("find", "snow", "--docs", str(tmp_path / "note.md")).stdout
    assert pw("find", "zzz").returncode == 1


def test_index_ignores_outputs_links_and_unreadable_files(tmp_path):
    (tmp_path / "output").mkdir()
    (tmp_path / "output/a.md").write_text("mine")
    (tmp_path / "b.md").write_text("1. Scope\n")
    (tmp_path / "c.docx").write_bytes(b"broken")
    (tmp_path / "d.bin").write_bytes(b"\0")
    (tmp_path / "e.md").symlink_to("/etc/hostname")
    found, unread = docs.load(tmp_path)
    assert [d.path for d in found] == ["b.md"] and len(unread) == 2
