import json

import pytest

from redline.llm_adapter import build_prompt, llm_summary
from redline.report import render_html, render_redline_html, write_html, write_json
from redline.summary import counts_by_level, describe_change, offline_summary, ranked


def test_summary_is_deterministic(msa_result):
    a = offline_summary(msa_result.changes, title="X")
    b = offline_summary(msa_result.changes, title="X")
    assert a == b and a["generator"] == "offline-deterministic"


def test_summary_mentions_disclaimer(msa_result):
    assert "not legal advice" in msa_result.summary["text"]


def test_summary_top_change_is_highest_score(msa_result):
    top = ranked(msa_result.changes)[0]
    assert msa_result.summary["top_changes"][0].startswith(top.label)


def test_ranked_excludes_unchanged_and_sorted(msa_result):
    r = ranked(msa_result.changes)
    assert all(c.change_type != "unchanged" for c in r)
    assert [c.materiality_score for c in r] == sorted((c.materiality_score for c in r), reverse=True)
    assert sum(counts_by_level(msa_result.changes).values()) == len(msa_result.changes)


def test_describe_change_added(msa_result):
    c = next(c for c in msa_result.changes if c.change_type == "added")
    assert "was added" in describe_change(c)


def test_html_report_structure(msa_result):
    h = render_html(msa_result)
    assert h.startswith("<!DOCTYPE html>") and "<ins>" in h and "<del>" in h
    assert 'class="num"' in h and "not legal advice" in h


def test_html_escapes_content():
    from redline.pipeline import compare_texts
    r = compare_texts("1. A. safe text", "1. A. <script>alert(1)</script> text")
    h = render_html(r)
    assert "<script>alert" not in h and "&lt;script&gt;" in h


def test_redline_html_highlights_numbers(msa_result):
    c = next(c for c in msa_result.changes if c.heading == "Fees and Payment")
    h = render_redline_html(c)
    assert '<ins><mark class="num">132,000</mark></ins>' in h
    assert '<del><mark class="num">forty-five</mark></del>' not in h  # word numbers stay plain text


def test_write_json_roundtrip(tmp_path, msa_result):
    p = write_json(msa_result, tmp_path / "o.json")
    d = json.loads(p.read_text())
    assert d["clause_counts"] == {"old": 17, "new": 17}
    assert len(d["changes"]) == len(msa_result.changes)
    assert d["disclaimer"].endswith("Not legal advice.")


def test_json_changed_only(msa_result):
    d = msa_result.to_dict(include_unchanged=False)
    assert all(c["change_type"] != "unchanged" for c in d["changes"]) and len(d["changes"]) == 10


def test_json_diff_reconstructs_new_text(msa_result):
    for c in msa_result.to_dict()["changes"]:
        if c["change_type"] == "modified":
            assert "".join(o["text"] for o in c["diff"] if o["op"] != "delete") == c["new_text"]


def test_write_html(tmp_path, nda_result):
    p = write_html(nda_result, tmp_path / "sub" / "r.html", chart_png="c.png")
    assert p.exists() and 'src="c.png"' in p.read_text()


def test_prompt_contains_only_changed(msa_result):
    p = build_prompt(msa_result.changes)
    assert "Limitation of Liability" in p and "Entire Agreement" not in p


def test_llm_summary_without_fn_is_offline(msa_result):
    assert llm_summary(msa_result.changes)["generator"] == "offline-deterministic"


def test_llm_summary_with_fake_fn(msa_result):
    seen = {}

    def fake(system, prompt):
        seen["prompt"] = prompt
        return "  - fake bullet\nNot legal advice.  "

    out = llm_summary(msa_result.changes, completion_fn=fake)
    assert out["generator"] == "llm" and out["text"].startswith("- fake bullet") and "Perspective" in seen["prompt"]


def test_llm_summary_falls_back_on_error(msa_result):
    def boom(system, prompt):
        raise RuntimeError("network down")

    out = llm_summary(msa_result.changes, completion_fn=boom)
    assert out["generator"] == "offline-deterministic" and out["llm_error"] == "network down"


def test_charts_write_pngs(tmp_path, msa_result):
    from redline.charts import change_overview_chart, redline_snapshot
    a = change_overview_chart(msa_result, tmp_path / "a.png")
    b = redline_snapshot(msa_result, tmp_path / "b.png", top_n=2)
    for p in (a, b):
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and p.stat().st_size > 5000


def test_chart_handles_no_changes(tmp_path):
    from redline.charts import change_overview_chart, redline_snapshot
    from redline.pipeline import compare_texts
    r = compare_texts("1. A. same", "1. A. same")
    assert change_overview_chart(r, tmp_path / "a.png").exists()
    assert redline_snapshot(r, tmp_path / "b.png").exists()
