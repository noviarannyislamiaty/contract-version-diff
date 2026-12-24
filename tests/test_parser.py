import pytest

from redline.parser import parse_file, parse_text

SAMPLE = """# TITLE LINE
Intro paragraph one.

1. Definitions. Words mean things.
2. Payment. Pay within 30 days.
continued line here.
2.1 Sub clause text without heading that goes on and on for a while past sixty characters.
## 3. Governing Law. Laws of Ruritania.
"""


def test_parses_numbered_clauses():
    cl = parse_text(SAMPLE)
    assert [c.number for c in cl] == ["preamble", "1", "2", "2.1", "3"]
    assert [c.index for c in cl] == list(range(len(cl)))


def test_preamble_excludes_title_and_can_be_disabled():
    assert parse_text(SAMPLE)[0].text == "Intro paragraph one."
    assert parse_text(SAMPLE, include_preamble=False)[0].number == "1"


def test_heading_split():
    cl = parse_text(SAMPLE)
    assert cl[1].heading == "Definitions"
    assert cl[1].text == "Words mean things."


def test_continuation_lines_joined():
    cl = parse_text(SAMPLE)
    assert cl[2].text == "Pay within 30 days. continued line here."


def test_subclause_level_and_markdown_prefix():
    cl = parse_text(SAMPLE)
    assert cl[3].level == 2 and cl[3].heading == ""
    assert cl[4].heading == "Governing Law"


def test_clause_number_variants():
    lines = {"Clause 7. Notices. Text.": "7", "Section 2.1 Scope text here.": "2.1", "12 Termination. Text.": "12"}
    assert {l: parse_text(l)[0].number for l in lines} == lines


def test_empty_text_gives_no_clauses():
    assert parse_text("") == []


def test_crlf_handled():
    cl = parse_text("1. Alpha. one\r\n2. Beta. two\r\n")
    assert [c.text for c in cl] == ["one", "two"]


def test_full_text_and_label():
    c = parse_text("4. Fees and Payment. Pay now.")[0]
    assert c.full_text == "Fees and Payment. Pay now."
    assert c.label == "4 Fees and Payment"


def test_sample_msa_clause_count(data_dir):
    cl = parse_file(data_dir / "msa_v1.md")
    assert len(cl) == 17 and cl[0].number == "preamble"


def test_sample_nda_title_dropped(data_dir):
    cl = parse_file(data_dir / "nda_v1.txt")
    assert "Version 1" not in cl[0].text
    assert len(cl) == 11


def test_docx_matches_markdown(data_dir):
    pytest.importorskip("docx")
    a = parse_file(data_dir / "msa_v2.md")
    b = parse_file(data_dir / "msa_v2.docx")
    assert [(c.number, c.heading, c.text) for c in a] == [(c.number, c.heading, c.text) for c in b]


def test_docx_roundtrip(tmp_path):
    pytest.importorskip("docx")
    from redline.docx_io import text_to_docx
    p = text_to_docx("1. Alpha. First.\n2. Beta. Second.", tmp_path / "x.docx")
    assert [c.heading for c in parse_file(p)] == ["Alpha", "Beta"]
