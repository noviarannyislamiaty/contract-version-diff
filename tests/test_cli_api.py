import json

import pytest
from fastapi.testclient import TestClient

from redline.api import app
from redline.cli import main
from redline.evaluate import make_variant, run
from redline.parser import parse_file

client = TestClient(app)
OLD = "1. Payment. Pay within 30 days.\n2. Governing Law. The laws of Ruritania apply."
NEW = "1. Governing Law. The laws of Freedonia apply.\n2. Payment. Pay within 10 days."


def test_health_and_playbook_endpoints():
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    r = client.get("/playbook")
    assert r.status_code == 200 and any(x["rule_id"] == "liability_cap_reduced" for x in r.json())


def test_compare_endpoint():
    r = client.post("/compare", json={"old_text": OLD, "new_text": NEW})
    assert r.status_code == 200
    rules = {h["rule_id"] for c in r.json()["changes"] for h in c["rule_hits"]}
    assert {"governing_law_changed", "payment_terms_shortened"} <= rules


def test_compare_endpoint_include_unchanged():
    r = client.post("/compare", json={"old_text": "1. A. x", "new_text": "1. A. x", "include_unchanged": True})
    assert r.json()["changes"][0]["change_type"] == "unchanged"


def test_compare_html_endpoint():
    r = client.post("/compare/html", json={"old_text": OLD, "new_text": NEW, "title": "T"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "<ins>" in r.text


def test_compare_bad_perspective():
    r = client.post("/compare", json={"old_text": OLD, "new_text": NEW, "perspective": "judge"})
    assert r.status_code == 422


def test_compare_empty_text_rejected():
    assert client.post("/compare", json={"old_text": "", "new_text": NEW}).status_code == 422


def test_compare_threshold_out_of_range():
    assert client.post("/compare", json={"old_text": OLD, "new_text": NEW, "threshold": 2}).status_code == 422


def test_cli_compare(tmp_path, data_dir, capsys):
    rc = main(["compare", str(data_dir / "nda_v1.txt"), str(data_dir / "nda_v2.txt"), "--out", str(tmp_path / "nda")])
    assert rc == 0
    for suffix in ("_redline.html", "_changes.json", "_changes.png", "_redline.png"):
        assert (tmp_path / f"nda{suffix}").exists()
    assert "Top changes" in capsys.readouterr().out


def test_cli_compare_no_png(tmp_path, data_dir):
    main(["compare", str(data_dir / "msa_v1.md"), str(data_dir / "msa_v2.md"), "--out", str(tmp_path / "m"), "--no-png"])
    assert not (tmp_path / "m_changes.png").exists() and (tmp_path / "m_changes.json").exists()


def test_cli_missing_file(tmp_path):
    assert main(["compare", str(tmp_path / "nope.txt"), str(tmp_path / "nope2.txt")]) == 2


def test_cli_playbook(capsys):
    main(["playbook"])
    assert len(json.loads(capsys.readouterr().out)) >= 20


def test_cli_demo(tmp_path):
    assert main(["demo", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "msa_changes.png").exists() and (tmp_path / "nda_redline.html").exists()


def test_cli_provider_perspective(tmp_path, data_dir):
    main(["compare", str(data_dir / "msa_v1.md"), str(data_dir / "msa_v2.md"), "--out", str(tmp_path / "p"),
          "--perspective", "provider", "--no-png"])
    assert json.loads((tmp_path / "p_changes.json").read_text())["perspective"] == "provider"


def test_expected_alignment_ground_truth(data_dir, msa_result, nda_result):
    exp = json.loads((data_dir / "expected_alignment.json").read_text())
    for name, res in (("msa", msa_result), ("nda", nda_result)):
        got = {c.old.number: (c.new.number if c.new else None) for c in res.changes if c.old}
        assert got == exp[name]["pairs"]
        added = sorted(c.new.number for c in res.changes if c.change_type == "added")
        assert added == exp[name]["added"]
        assert sorted(c.old.number for c in res.changes if c.moved) == exp[name]["moved"]


def test_make_variant_is_seeded(data_dir):
    old = parse_file(data_dir / "msa_v1.md")
    a, b = make_variant(old, 3), make_variant(old, 3)
    assert [c.text for c in a[1]] == [c.text for c in b[1]] and a[2] == b[2]


def test_alignment_beats_naive_baseline(data_dir):
    rep = run(parse_file(data_dir / "msa_v1.md"), seeds=10)
    assert rep["hungarian_tfidf_mean_accuracy"] >= 0.95
    assert rep["hungarian_tfidf_mean_accuracy"] > rep["naive_by_number_mean_accuracy"]
