"""Turn aligned clause pairs into classified ClauseChange records."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .align import AlignedPair, align_clauses, detect_moves
from .diff import DiffOp, change_ratio, word_diff, word_stats
from .numeric import NumericChange, compare_numbers
from .parser import Clause

CHANGE_TYPES = ("added", "deleted", "modified", "moved", "unchanged")

TOPIC_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("liability", ("limitation of liability", "liability")),
    ("indemnity", ("indemnif", "indemnity", "hold harmless")),
    ("governing_law", ("governing law", "jurisdiction", "laws of")),
    ("payment", ("fees", "payment", "invoice")),
    ("termination", ("termination", "terminate")),
    ("term", ("term", "renew")),
    ("confidentiality", ("confidential",)),
    ("data_protection", ("data protection", "personal data")),
    ("warranty", ("warrant",)),
    ("insurance", ("insurance",)),
    ("ip", ("intellectual property", "licence", "license")),
    ("non_solicitation", ("solicit",)),
    ("residuals", ("residual", "unaided memory")),
    ("exclusions", ("exclusion", "does not include")),
    ("remedies", ("remed", "injunctive")),
    ("notices", ("notice",)),
]


def detect_topic(heading: str, text: str) -> str:
    h = (heading or "").lower()
    for topic, kws in TOPIC_KEYWORDS:
        if any(k in h for k in kws):
            return topic
    t = (text or "").lower()
    for topic, kws in TOPIC_KEYWORDS:
        if any(k in t for k in kws):
            return topic
    return "general"


@dataclass
class RuleHit:
    rule_id: str
    title: str
    party_at_risk: str
    weight: float
    applied_weight: float
    evidence: str

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class ClauseChange:
    change_id: str
    change_type: str
    old: Clause | None
    new: Clause | None
    similarity: float
    moved: bool = False
    renumbered: bool = False
    ops: list[DiffOp] = field(default_factory=list)
    numeric_changes: list[NumericChange] = field(default_factory=list)
    change_ratio: float = 0.0
    words_inserted: int = 0
    words_deleted: int = 0
    topic: str = "general"
    rule_hits: list[RuleHit] = field(default_factory=list)
    materiality_score: float = 0.0
    materiality_level: str = "none"

    @property
    def heading(self) -> str:
        c = self.new or self.old
        return c.heading if c else ""

    @property
    def label(self) -> str:
        if (self.old or self.new).number == "preamble":  # type: ignore[union-attr]
            return "Preamble"
        if self.old is None:
            return f"§{self.new.number} (new) {self.heading}".strip()  # type: ignore[union-attr]
        if self.new is None:
            return f"§{self.old.number} (removed) {self.heading}".strip()
        o, n = self.old.number, self.new.number
        if o == n:
            return f"§{n} {self.heading}".strip()
        return f"§{o}→§{n} {self.heading}".strip()

    @property
    def old_text(self) -> str:
        return self.old.full_text if self.old else ""

    @property
    def new_text(self) -> str:
        return self.new.full_text if self.new else ""

    def inserted_text(self) -> str:
        return " ".join(o.text for o in self.ops if o.op == "insert")

    def deleted_text(self) -> str:
        return " ".join(o.text for o in self.ops if o.op == "delete")

    def to_dict(self) -> dict:
        return {
            "change_id": self.change_id,
            "change_type": self.change_type,
            "label": self.label,
            "heading": self.heading,
            "topic": self.topic,
            "old_number": self.old.number if self.old else None,
            "new_number": self.new.number if self.new else None,
            "similarity": round(self.similarity, 4),
            "moved": self.moved,
            "renumbered": self.renumbered,
            "change_ratio": round(self.change_ratio, 4),
            "words_inserted": self.words_inserted,
            "words_deleted": self.words_deleted,
            "numeric_changes": [n.to_dict() for n in self.numeric_changes],
            "rule_hits": [h.to_dict() for h in self.rule_hits],
            "materiality_score": round(self.materiality_score, 1),
            "materiality_level": self.materiality_level,
            "old_text": self.old_text,
            "new_text": self.new_text,
            "diff": [o.to_dict() for o in self.ops],
        }


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def classify_pairs(pairs: list[AlignedPair]) -> list[ClauseChange]:
    moved_idx = detect_moves(pairs)
    changes: list[ClauseChange] = []
    for k, p in enumerate(pairs):
        cid = f"C{k + 1:03d}"
        if p.status == "added":
            ops = [DiffOp("insert", p.new.full_text)]  # type: ignore[union-attr]
            ch = ClauseChange(cid, "added", None, p.new, 0.0, ops=ops,
                              numeric_changes=compare_numbers("", p.new.full_text),  # type: ignore[union-attr]
                              change_ratio=1.0)
        elif p.status == "deleted":
            ops = [DiffOp("delete", p.old.full_text)]  # type: ignore[union-attr]
            ch = ClauseChange(cid, "deleted", p.old, None, 0.0, ops=ops,
                              numeric_changes=compare_numbers(p.old.full_text, ""),  # type: ignore[union-attr]
                              change_ratio=1.0)
        else:
            o, n = p.old, p.new
            assert o is not None and n is not None
            ops = word_diff(o.full_text, n.full_text)
            text_changed = _norm(o.full_text) != _norm(n.full_text)
            moved = k in moved_idx
            ctype = "modified" if text_changed else ("moved" if moved else "unchanged")
            ch = ClauseChange(cid, ctype, o, n, p.similarity, moved=moved,
                              renumbered=o.number != n.number, ops=ops,
                              numeric_changes=compare_numbers(o.full_text, n.full_text) if text_changed else [],
                              change_ratio=change_ratio(ops) if text_changed else 0.0)
        stats = word_stats(ch.ops)
        ch.words_inserted, ch.words_deleted = stats["words_inserted"], stats["words_deleted"]
        c = ch.new or ch.old
        ch.topic = detect_topic(c.heading, c.text) if c else "general"
        changes.append(ch)
    return changes


def compare_clauses(old: list[Clause], new: list[Clause], threshold: float = 0.30) -> list[ClauseChange]:
    return classify_pairs(align_clauses(old, new, threshold=threshold))
