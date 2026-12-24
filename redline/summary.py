"""Deterministic, offline change summary (no network, no randomness)."""
from __future__ import annotations

from collections import Counter

from .classify import CHANGE_TYPES, ClauseChange

LEVEL_ORDER = ["critical", "high", "medium", "low", "none"]


def counts_by_type(changes: list[ClauseChange]) -> dict[str, int]:
    c = Counter(ch.change_type for ch in changes)
    return {t: c.get(t, 0) for t in CHANGE_TYPES}


def counts_by_level(changes: list[ClauseChange]) -> dict[str, int]:
    c = Counter(ch.materiality_level for ch in changes)
    return {lvl: c.get(lvl, 0) for lvl in LEVEL_ORDER}


def ranked(changes: list[ClauseChange]) -> list[ClauseChange]:
    """Changed clauses, most material first; ties broken by document order."""
    changed = [ch for ch in changes if ch.change_type != "unchanged"]
    return sorted(changed, key=lambda ch: (-ch.materiality_score, ch.change_id))


def describe_change(ch: ClauseChange) -> str:
    label = ch.label
    if ch.change_type == "added":
        lead = f"{label} was added."
    elif ch.change_type == "deleted":
        lead = f"{label} was deleted."
    elif ch.change_type == "moved":
        lead = f"{label} was moved/renumbered without wording changes."
    else:
        lead = f"{label} was modified (+{ch.words_inserted}/-{ch.words_deleted} words"
        lead += ", also moved)." if ch.moved else ")."
    details = [h.evidence for h in ch.rule_hits]
    shown = {d.lower() for d in details}
    for n in ch.numeric_changes:
        if n.old and n.new and not any(n.old.text.lower() in d and n.new.text.lower() in d for d in shown):
            details.append(f"{n.kind.capitalize()} changed: {n.old.text} -> {n.new.text}")
    if details:
        lead += " " + "; ".join(details) + "."
    return lead


def offline_summary(changes: list[ClauseChange], title: str = "Contract comparison",
                    perspective: str = "customer", top_n: int = 5) -> dict:
    by_type = counts_by_type(changes)
    by_level = counts_by_level(changes)
    top = ranked(changes)[:top_n]
    total_changed = sum(v for k, v in by_type.items() if k != "unchanged")
    headline = (
        f"{title}: {total_changed} of {len(changes)} clauses changed "
        f"({by_type['modified']} modified, {by_type['added']} added, {by_type['deleted']} deleted, "
        f"{by_type['moved']} moved only). "
        f"{by_level['critical']} critical and {by_level['high']} high-materiality changes "
        f"from the {perspective} perspective."
    )
    flagged = sorted({h.title for ch in changes for h in ch.rule_hits if h.applied_weight >= 15})
    bullets = [describe_change(ch) for ch in top]
    text = headline + "\n\nTop changes:\n" + "\n".join(f"- {b}" for b in bullets)
    if flagged:
        text += "\n\nPlaybook flags: " + ", ".join(flagged) + "."
    text += "\n\nThis is an automated review aid, not legal advice."
    return {
        "headline": headline,
        "top_changes": bullets,
        "playbook_flags": flagged,
        "counts_by_type": by_type,
        "counts_by_level": by_level,
        "text": text,
        "generator": "offline-deterministic",
    }
