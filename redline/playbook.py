"""Materiality playbook: rules for risky contract changes + scoring.

Each rule inspects a ClauseChange and returns evidence (str) when it fires.
``party_at_risk`` is "customer", "provider" or "either"; when reviewing from
one perspective, rules that put the *other* side at risk are down-weighted
(they are usually favourable to you) but still reported.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from .classify import ClauseChange, RuleHit

OFF_SIDE_FACTOR = 0.3
BASE_SCORES = {"added": 15.0, "deleted": 20.0, "moved": 3.0, "unchanged": 0.0}
LEVELS = [(60, "critical"), (35, "high"), (15, "medium"), (0.0001, "low")]


def _dur(ch: ClauseChange, direction: str, unit: str | None = None):
    for n in ch.numeric_changes:
        if n.kind == "duration" and n.direction == direction and (unit is None or n.new.unit == unit or n.old.unit == unit):
            return n
    return None


def _money(ch: ClauseChange, direction: str):
    return next((n for n in ch.numeric_changes if n.kind == "money" and n.direction == direction), None)


def _inserted(ch: ClauseChange, pattern: str) -> bool:
    """Pattern appears in new text but not in old text."""
    return bool(re.search(pattern, ch.new_text, re.I)) and not re.search(pattern, ch.old_text, re.I)


def _removed(ch: ClauseChange, pattern: str) -> bool:
    return bool(re.search(pattern, ch.old_text, re.I)) and not re.search(pattern, ch.new_text, re.I)


JURISDICTION_RE = re.compile(r"laws of (?:the )?(?:State of )?((?:[A-Z][a-z]+)(?: (?:and )?[A-Z][a-z]+)*)")


def jurisdictions(text: str) -> set[str]:
    return {m.group(1) for m in JURISDICTION_RE.finditer(text)}


# --- rule checks -----------------------------------------------------------

def r_liability_cap_reduced(ch):
    if ch.topic != "liability" or ch.change_type != "modified":
        return None
    m = _money(ch, "decreased")
    if m:
        return f"Cap amount reduced: {m.old.text} -> {m.new.text}"
    d = _dur(ch, "decreased")
    if d:
        return f"Look-back period reduced: {d.old.text} -> {d.new.text}"
    if _removed(ch, r"\bgreater\b") and _inserted(ch, r"\blesser\b"):
        return "'greater of' replaced by 'lesser of'"
    return None


def r_liability_cap_increased(ch):
    if ch.topic != "liability" or ch.change_type != "modified":
        return None
    m = _money(ch, "increased")
    return f"Cap amount increased: {m.old.text} -> {m.new.text}" if m else None


def r_payment_shortened(ch):
    if ch.topic != "payment":
        return None
    d = _dur(ch, "decreased", "day")
    return f"Payment period shortened: {d.old.text} -> {d.new.text}" if d else None


def r_payment_lengthened(ch):
    if ch.topic != "payment":
        return None
    d = _dur(ch, "increased", "day")
    return f"Payment period lengthened: {d.old.text} -> {d.new.text}" if d else None


def r_fees_increased(ch):
    if ch.topic != "payment":
        return None
    m = _money(ch, "increased")
    return f"Fee increased: {m.old.text} -> {m.new.text}" if m else None


def r_auto_renewal(ch):
    if ch.change_type in ("modified", "added") and _inserted(ch, r"automatic(?:ally)?\s+renew|auto-renew"):
        return "Automatic renewal language introduced"
    return None


def r_governing_law(ch):
    if ch.change_type != "modified":
        return None
    old_j, new_j = jurisdictions(ch.old_text), jurisdictions(ch.new_text)
    if old_j and new_j and old_j != new_j:
        return f"Governing law changed: {', '.join(sorted(old_j))} -> {', '.join(sorted(new_j))}"
    return None


def r_termination_notice(ch):
    if ch.topic != "termination":
        return None
    d = _dur(ch, "decreased")
    return f"Termination notice shortened: {d.old.text} -> {d.new.text}" if d else None


def r_confidentiality_term(ch):
    if not re.search(r"surviv", ch.new_text, re.I) or not re.search(r"confidential", ch.new_text, re.I):
        return None
    idx = re.search(r"surviv", ch.new_text, re.I).start()
    cands = [n for n in ch.numeric_changes if n.kind == "duration" and n.direction == "decreased"
             and n.new is not None and n.new.unit in ("year", "month")]
    if not cands:
        return None
    d = min(cands, key=lambda n: abs(n.new.start - idx))  # the duration nearest "survive"
    return f"Confidentiality survival reduced: {d.old.text} -> {d.new.text}"


def r_indemnity_removed(ch):
    if ch.change_type == "deleted" and ch.topic == "indemnity":
        return "Indemnity clause deleted"
    if ch.change_type == "modified" and _removed(ch, r"indemnif"):
        return "Indemnity wording removed"
    return None


def r_insurance_removed(ch):
    if ch.change_type == "deleted" and ch.topic == "insurance":
        return "Insurance obligation deleted"
    return None


def r_residuals(ch):
    if ch.change_type in ("added", "modified") and _inserted(ch, r"residual|unaided memory"):
        return "Residuals clause lets the other side reuse retained know-how"
    return None


def r_non_solicit(ch):
    if ch.change_type in ("added", "modified") and _inserted(ch, r"\bsolicit"):
        return "New non-solicitation restriction"
    return None


def r_warranty_weakened(ch):
    if ch.topic != "warranty" or ch.change_type != "modified":
        return None
    d = _dur(ch, "decreased")
    if d:
        return f"Warranty period shortened: {d.old.text} -> {d.new.text}"
    if _inserted(ch, r"\bmaterially\b") or _removed(ch, r"workmanlike"):
        return "Warranty standard softened"
    return None


def r_breach_notice(ch):
    if ch.topic != "data_protection":
        return None
    d = _dur(ch, "increased")
    return f"Breach notification window extended: {d.old.text} -> {d.new.text}" if d else None


def r_definition_narrowed(ch):
    if ch.change_type != "modified" or "confidential" not in ch.new_text.lower():
        return None
    if _removed(ch, r"\borally\b") or _inserted(ch, r"clearly marked"):
        return "Definition of Confidential Information narrowed"
    return None


def r_new_exclusion(ch):
    if ch.topic == "exclusions" and ch.change_type == "modified" and ch.words_inserted >= 3:
        return "New carve-out from confidentiality obligations"
    return None


def r_disclosure_widened(ch):
    if ch.change_type == "modified" and (_inserted(ch, r"affiliates") or _inserted(ch, r"contractors")):
        return "Permitted recipients broadened"
    return None


def r_remedies_removed(ch):
    if ch.change_type == "deleted" and ch.topic == "remedies":
        return "Remedies / injunctive relief clause deleted"
    return None


def r_date_changed(ch):
    n = next((n for n in ch.numeric_changes if n.kind == "date" and n.old and n.new), None)
    return f"Date changed: {n.old.text} -> {n.new.text}" if n else None


def r_advance_payment(ch):
    if ch.topic == "payment" and _inserted(ch, r"in advance"):
        return "Payment moved to in advance"
    if ch.topic == "payment" and _removed(ch, r"undisputed"):
        return "Right to withhold disputed amounts removed"
    return None


@dataclass(frozen=True)
class Rule:
    rule_id: str
    title: str
    party_at_risk: str
    weight: float
    check: Callable[[ClauseChange], str | None]

    def to_dict(self) -> dict:
        return {"rule_id": self.rule_id, "title": self.title,
                "party_at_risk": self.party_at_risk, "weight": self.weight}


PLAYBOOK: list[Rule] = [
    Rule("liability_cap_reduced", "Liability cap reduced", "customer", 45, r_liability_cap_reduced),
    Rule("liability_cap_increased", "Liability cap increased", "provider", 35, r_liability_cap_increased),
    Rule("payment_terms_shortened", "Payment terms shortened", "customer", 25, r_payment_shortened),
    Rule("payment_terms_lengthened", "Payment terms lengthened", "provider", 25, r_payment_lengthened),
    Rule("fees_increased", "Fees increased", "customer", 20, r_fees_increased),
    Rule("payment_in_advance", "Payment mechanics tightened", "customer", 10, r_advance_payment),
    Rule("auto_renewal_added", "Auto-renewal added", "customer", 30, r_auto_renewal),
    Rule("governing_law_changed", "Governing law / forum changed", "either", 35, r_governing_law),
    Rule("termination_notice_reduced", "Termination notice reduced", "either", 20, r_termination_notice),
    Rule("confidentiality_term_reduced", "Confidentiality term reduced", "either", 25, r_confidentiality_term),
    Rule("indemnity_removed", "Indemnity removed", "customer", 45, r_indemnity_removed),
    Rule("insurance_removed", "Insurance obligation removed", "customer", 25, r_insurance_removed),
    Rule("residuals_added", "Residuals clause added", "either", 35, r_residuals),
    Rule("non_solicit_added", "Non-solicitation added", "customer", 15, r_non_solicit),
    Rule("warranty_weakened", "Warranty weakened", "customer", 20, r_warranty_weakened),
    Rule("breach_notice_extended", "Breach notice window extended", "customer", 20, r_breach_notice),
    Rule("definition_narrowed", "Confidential Information definition narrowed", "either", 20, r_definition_narrowed),
    Rule("new_exclusion", "New confidentiality exclusion", "either", 15, r_new_exclusion),
    Rule("disclosure_widened", "Permitted disclosure widened", "either", 15, r_disclosure_widened),
    Rule("remedies_removed", "Remedies clause removed", "either", 20, r_remedies_removed),
    Rule("date_changed", "Key date changed", "either", 5, r_date_changed),
]

PERSPECTIVES = ("customer", "provider", "neutral")


def level_for(score: float) -> str:
    for threshold, name in LEVELS:
        if score >= threshold:
            return name
    return "none"


def base_score(ch: ClauseChange) -> float:
    if ch.change_type == "modified":
        s = 5.0 + 30.0 * ch.change_ratio
        if ch.moved:
            s += 3.0
        return s
    return BASE_SCORES[ch.change_type]


def score_change(ch: ClauseChange, perspective: str = "customer", rules: list[Rule] | None = None) -> ClauseChange:
    """Apply playbook rules and set rule_hits, materiality_score and level (in place)."""
    if perspective not in PERSPECTIVES:
        raise ValueError(f"perspective must be one of {PERSPECTIVES}")
    rules = PLAYBOOK if rules is None else rules
    ch.rule_hits = []
    if ch.change_type == "unchanged":
        ch.materiality_score, ch.materiality_level = 0.0, "none"
        return ch
    score = base_score(ch)
    score += min(15.0, 5.0 * len(ch.numeric_changes))
    for rule in rules:
        evidence = rule.check(ch)
        if not evidence:
            continue
        on_side = perspective == "neutral" or rule.party_at_risk in (perspective, "either")
        applied = rule.weight if on_side else rule.weight * OFF_SIDE_FACTOR
        ch.rule_hits.append(RuleHit(rule.rule_id, rule.title, rule.party_at_risk, rule.weight, applied, evidence))
        score += applied
    ch.materiality_score = min(100.0, round(score, 1))
    ch.materiality_level = level_for(ch.materiality_score)
    return ch


def score_all(changes: list[ClauseChange], perspective: str = "customer") -> list[ClauseChange]:
    for ch in changes:
        score_change(ch, perspective)
    return changes
