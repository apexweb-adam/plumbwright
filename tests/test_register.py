import pytest

from plumbwright.toolkit import docs, register

CRITERIA = """# SDC-7 Structural Design Criteria, Rev 2
Issued 14 May 2026. Supersedes Rev 1.

2. Stability
2.1 The factor of safety against sliding shall be at least 1.5.
2.2 Bearing pressure shall not exceed 3.5 ksf.
2.2.1 For temporary works the limit is 5 ksf.
3. Loads
3.1 The surcharge is 250 psf over 1,200 ft of wall:
(a) apply it to the heel;
(b) add 15 percent for impact.
Table 3-1 Wind
zone 1 | 30 psf
"""
OLD = "# SDC-7 Structural Design Criteria, Rev 1\nSUPERSEDED\n\n2.1 The factor of safety shall be at least 1.25.\n2.2 Bearing 4 ksf.\n3. Loads\n"
LETTER = "# OL-09 Owner letter\n1. Casings shall be ductile iron.\n2. No louder than 83 dBA.\n3. Keep the header.\n"


@pytest.fixture
def library():
    return register.Library([docs.make_document("criteria/SDC-7_Structural_Design_Criteria_Rev2.md", CRITERIA),
                             docs.make_document("criteria/old/SDC-7_Structural_Design_Criteria_Rev1.md", OLD),
                             docs.make_document("letters/OL-09_Owner_Letter.md", LETTER)])


def codes(library, document, clause, value, unit=""):
    table = [["Document", "Clause", "Requirement", "Value", "Unit"], [document, clause, "r", value, unit]]
    return [f.code for f in register.check(table, library).findings]


@pytest.mark.parametrize(("document", "clause", "value", "unit"), [
    ("SDC-7 Structural Design Criteria Rev 2", "2.1", "1.5", ""), ("SDC-7 Rev 2", "Section 2.2", "3.5", "ksf"), 
    ("criteria/SDC-7_Structural_Design_Criteria_Rev2.md", "cl. 3.1", "250", "psf"), ("SDC-7 Rev 2", "3.1(b)", "15 percent", ""),
    ("SDC-7 Rev 2", "3.1", "1200", "ft"), ("SDC-7 Rev 2", "Table 3-1", "30", "psf"), ("OL-09 Owner letter", "2", "83", "dBA"),
    ("SDC-7 Rev 2", "2", "1.5", ""), ("OL-09 Owner letter", "1", "ductile iron", ""),
])
def test_correct_rows_pass(library, document, clause, value, unit):
    assert codes(library, document, clause, value, unit) == []


@pytest.mark.parametrize(("document", "clause", "value", "unit", "code"), [
    ("SDC-7 Rev 1", "2.1", "1.25", "", "superseded"), ("SDC-7 Rev 2", "9.4", "1.5", "", "unknown-clause"),
    ("SDC-7 Rev 2", "2.1", "3.5", "", "number-in-other-clause"), ("SDC-7 Rev 2", "2.1", "1.7", "", "number-not-in-document"),
    ("SDC-7 Rev 2", "2.2", "3500 psf", "", "number-not-in-document"),
    ("SDC-7 Rev 2", "2.2", "3.5", "psf", "unit-mismatch"), ("SDC-7 Rev 2", "2.2", "3.5 kPa", "", "unit-mismatch"),
    ("Hydraulic model QX-55", "2.1", "1.5", "", "unknown-document"), ("SDC-7 Rev 2", "", "1.5", "", "no-source"),
    ("SDC-7 Rev 2", "2.1, 2.2, 3.1, 2.2.1", "1.5", "", "too-many-clauses"), ("SDC-7 Rev 2", "2.1", "1 2 3 4 5 6 7 8 9", "", "too-many-numbers"),
])
def test_wrong_rows_are_named(library, document, clause, value, unit, code):
    assert code in codes(library, document, clause, value, unit)


def test_the_message_says_where_the_number_is(library):
    table = [["document", "clause", "value"], ["SDC-7 Rev 2", "2.1", "250"]]
    assert "it is in 3.1" in register.check(table, library).findings[0].message


def test_duplicates_do_not_block(library):
    row = ["OL-09 Owner letter", "2", "83"]
    report = register.check([["document", "clause", "value"], row, row], library)
    assert [f.code for f in report.findings] == ["duplicate"] and report.precision == 1.0


def test_table_without_header(library):
    assert register.check([["a", "b"], ["c", "d"]], library).findings[0].code == "no-header"
    assert register.check([], library).rows == 0


def test_a_live_document_that_mentions_superseded_ones_is_live():
    for text in ("Issued today. Supersedes Rev 0.", "Documents marked SUPERSEDED are not in force.", "This memo supersedes the draft."):
        assert not docs.stale_reason("rules/TWP-09.md", text)
    for text in ("SUPERSEDED", "Status: SUPERSEDED by Rev 2", "10 April. This report has been withdrawn.", "This document is superseded."):
        assert docs.stale_reason("rules/TWP-09.md", f"Title\n{text}\n"), text


def test_requirements_that_no_row_cites_are_listed(library):
    report = register.check([["document", "clause", "value"], ["SDC-7 Rev 2", "2.1", "1.5"]], library)
    listed = {(path.split("/")[-1][:5], label) for path, label, _ in report.uncited}
    assert listed == {("SDC-7", "2.2"), ("OL-09", "1")}


def test_old_folders_are_not_live():
    assert docs.stale_reason("standards/old/EDS-4_Rev4.md", "EDS-4") and not docs.stale_reason("threshold/EDS-4_Rev5.md", "EDS-4")
