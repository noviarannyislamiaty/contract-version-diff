import pytest

from conftest import by_heading
from redline.classify import ClauseChange, compare_clauses, detect_topic
from redline.parser import Clause, parse_text
from redline.playbook import PLAYBOOK, base_score, jurisdictions, level_for, score_change


def compare(old, new, perspective="customer"):
    changes = compare_clauses(parse_text(old), parse_text(new))
    for c in changes:
        score_change(c, perspective)
    return [c for c in changes if c.change_type != "unchanged"]


def rule_ids(changes):
    return {h.rule_id for c in changes for h in c.rule_hits}


def test_detect_topic():
    cases = [("Limitation of Liability", "", "liability"), ("Fees and Payment", "", "payment"),
             ("Governing Law", "", "governing_law"), ("Misc", "shall indemnify the customer", "indemnity"),
             ("Misc", "nothing relevant", "general")]
    assert [detect_topic(h, t) for h, t, _ in cases] == [c[2] for c in cases]


def test_level_for():
    cases = {0: "none", 5: "low", 15: "medium", 35: "high", 60: "critical", 100: "critical"}
    assert {s: level_for(s) for s in cases} == cases


def test_jurisdictions():
    assert jurisdictions("governed by the laws of the State of New York") == {"New York"}
    assert jurisdictions("the laws of England and Wales") == {"England and Wales"}


def test_playbook_ids_unique_and_parties_valid():
    ids = [r.rule_id for r in PLAYBOOK]
    assert len(ids) == len(set(ids)) >= 20
    assert {r.party_at_risk for r in PLAYBOOK} <= {"customer", "provider", "either"}


def test_liability_cap_reduced_rule():
    ch = compare("1. Limitation of Liability. Liability shall not exceed USD 500,000.",
                 "1. Limitation of Liability. Liability shall not exceed USD 100,000.")
    assert "liability_cap_reduced" in rule_ids(ch)


def test_liability_greater_to_lesser():
    ch = compare("1. Limitation of Liability. Cap is the greater of fees or a fixed sum.",
                 "1. Limitation of Liability. Cap is the lesser of fees or a fixed sum.")
    assert "liability_cap_reduced" in rule_ids(ch)


def test_payment_lengthened_down_weighted_for_customer():
    old, new = "1. Payment. Pay within 30 days.", "1. Payment. Pay within 90 days."
    cust = compare(old, new, "customer")[0]
    prov = compare(old, new, "provider")[0]
    hit_c = next(h for h in cust.rule_hits if h.rule_id == "payment_terms_lengthened")
    hit_p = next(h for h in prov.rule_hits if h.rule_id == "payment_terms_lengthened")
    assert hit_c.applied_weight < hit_p.applied_weight
    assert prov.materiality_score > cust.materiality_score


def test_payment_shortened_rule():
    assert "payment_terms_shortened" in rule_ids(compare("1. Payment. Pay within 60 days.", "1. Payment. Pay within 10 days."))


def test_auto_renewal_rule():
    ch = compare("1. Term. Twelve months.", "1. Term. Twelve months and shall automatically renew each year.")
    assert "auto_renewal_added" in rule_ids(ch)


def test_auto_renewal_not_fired_if_already_present():
    ch = compare("1. Term. It shall automatically renew yearly.", "1. Term. It shall automatically renew monthly.")
    assert "auto_renewal_added" not in rule_ids(ch)


def test_governing_law_rule():
    ch = compare("1. Governing Law. The laws of Ruritania apply.", "1. Governing Law. The laws of Freedonia apply.")
    assert "governing_law_changed" in rule_ids(ch)


def test_termination_notice_rule():
    ch = compare("1. Termination. Terminate on 90 days notice.", "1. Termination. Terminate on 10 days notice.")
    assert "termination_notice_reduced" in rule_ids(ch)


def test_indemnity_deleted_rule():
    ch = compare("1. A. Alpha text here.\n2. Indemnification. Provider shall indemnify Customer.", "1. A. Alpha text here.")
    assert ch[0].change_type == "deleted" and "indemnity_removed" in rule_ids(ch)


def test_residuals_added_rule():
    ch = compare("1. A. Alpha text.", "1. A. Alpha text.\n2. Residuals. Personnel may use residual knowledge in unaided memory.")
    assert "residuals_added" in rule_ids(ch)


def test_unchanged_scores_zero():
    c = compare_clauses(parse_text("1. A. same"), parse_text("1. A. same"))[0]
    score_change(c)
    assert c.change_type == "unchanged" and c.materiality_score == 0 and c.rule_hits == []


def test_score_capped_at_100():
    c = ClauseChange("C1", "added", None, Clause("1", "Residuals", "residual unaided memory automatically renew solicit", 0), 0.0)
    c.topic = "residuals"
    score_change(c)
    assert c.materiality_score <= 100


def test_base_score_by_type():
    assert base_score(ClauseChange("x", "deleted", None, None, 0)) > base_score(ClauseChange("x", "moved", None, None, 0))


def test_invalid_perspective():
    c = ClauseChange("x", "added", None, Clause("1", "A", "b", 0), 0.0)
    with pytest.raises(ValueError):
        score_change(c, "judge")


def test_neutral_perspective_full_weights():
    c = compare("1. Payment. Pay within 30 days.", "1. Payment. Pay within 90 days.", "neutral")[0]
    assert all(h.applied_weight == h.weight for h in c.rule_hits)


# --- end-to-end checks on the bundled MSA ---------------------------------

def test_msa_counts(msa_result):
    assert msa_result.summary["counts_by_type"] == {"added": 1, "deleted": 1, "modified": 8, "moved": 0, "unchanged": 8}


def test_msa_data_protection_moved_and_modified(msa_result):
    c = by_heading(msa_result, "Data Protection")
    assert c.moved and c.change_type == "modified" and (c.old.number, c.new.number) == ("12", "7")


def test_msa_renumbered_unchanged_clause(msa_result):
    c = by_heading(msa_result, "Indemnification")
    assert c.change_type == "unchanged" and c.renumbered and not c.moved


def test_msa_insurance_deleted(msa_result):
    c = by_heading(msa_result, "Insurance")
    assert c.change_type == "deleted" and "insurance_removed" in {h.rule_id for h in c.rule_hits}


def test_msa_non_solicit_added(msa_result):
    c = by_heading(msa_result, "Non-Solicitation")
    assert c.change_type == "added" and c.new.number == "13"


def test_msa_expected_flags(msa_result):
    expected = [("Limitation of Liability", "liability_cap_reduced"), ("Fees and Payment", "payment_terms_shortened"),
                ("Fees and Payment", "fees_increased"), ("Term", "auto_renewal_added"),
                ("Governing Law", "governing_law_changed"), ("Termination", "termination_notice_reduced"),
                ("Confidentiality", "confidentiality_term_reduced"), ("Warranties", "warranty_weakened"),
                ("Data Protection", "breach_notice_extended")]
    for heading, rule in expected:
        assert rule in {h.rule_id for h in by_heading(msa_result, heading).rule_hits}, (heading, rule)


def test_msa_no_false_positive_provider_rules(msa_result):
    fired = {h.rule_id for c in msa_result.changes for h in c.rule_hits}
    assert not fired & {"payment_terms_lengthened", "liability_cap_increased", "indemnity_removed", "residuals_added"}


def test_msa_liability_numeric_changes(msa_result):
    nums = {(n.old.text, n.new.text) for n in by_heading(msa_result, "Limitation of Liability").numeric_changes}
    assert ("USD 500,000", "USD 250,000") in nums and ("twelve (12) months", "six (6) months") in nums


def test_msa_liability_is_critical(msa_result):
    assert by_heading(msa_result, "Limitation of Liability").materiality_level == "critical"


def test_msa_unchanged_clauses_have_no_flags(msa_result):
    assert all(not c.rule_hits for c in msa_result.changes if c.change_type == "unchanged")


def test_nda_term_moved_and_survival_flag(nda_result):
    c = by_heading(nda_result, "Term")
    assert c.moved
    hit = next(h for h in c.rule_hits if h.rule_id == "confidentiality_term_reduced")
    assert "five (5) years -> two (2) years" in hit.evidence


def test_nda_change_types(nda_result):
    cases = {"Residuals": "added", "Remedies": "deleted", "Obligations": "unchanged", "Exclusions": "modified"}
    assert {h: by_heading(nda_result, h).change_type for h in cases} == cases


def test_nda_expected_flags(nda_result):
    fired = {h.rule_id for c in nda_result.changes for h in c.rule_hits}
    assert {"definition_narrowed", "new_exclusion", "disclosure_widened", "remedies_removed",
            "residuals_added", "governing_law_changed", "confidentiality_term_reduced"} <= fired


def test_nda_preamble_unchanged(nda_result):
    assert nda_result.changes[0].label == "Preamble" and nda_result.changes[0].change_type == "unchanged"
