"""Alignment evaluation on synthetic perturbations of a contract.

For each seed: shuffle a block of clauses, renumber everything, edit wording
in some clauses, change numbers, delete one clause and insert one unrelated
clause. Measure pair accuracy of (a) Hungarian TF-IDF alignment and
(b) a naive baseline that matches clauses by clause number.
"""
from __future__ import annotations

import random
import time

from .align import align_clauses
from .parser import Clause

FILLER = [
    ("Publicity", "Neither party shall use the other party's name in any press release without prior written consent."),
    ("Force Majeure", "Neither party is liable for delay caused by events beyond its reasonable control, including flood or fire."),
    ("Subcontracting", "Provider may subcontract any part of the Services only with Customer's prior written approval."),
    ("Audit", "Customer may audit Provider's records relating to the Services once per calendar year on reasonable notice."),
]
SYNONYMS = {"shall": "will", "Agreement": "Contract", "party": "Party", "within": "no later than",
            "written": "prior written", "any": "each", "all": "every"}


def _perturb_text(text: str, rng: random.Random) -> str:
    words = text.split(" ")
    for i, w in enumerate(words):
        if w in SYNONYMS and rng.random() < 0.5:
            words[i] = SYNONYMS[w]
    out = " ".join(words)
    return out.replace("(30)", "(60)").replace("(12)", "(24)")


def make_variant(old: list[Clause], seed: int, edit_rate: float = 0.35):
    rng = random.Random(seed)
    body = [c for c in old if c.number != "preamble"]
    order = list(range(len(body)))
    a = rng.randrange(0, len(order) - 3)
    block = order[a:a + 3]
    rng.shuffle(block)
    order[a:a + 3] = block
    deleted = rng.choice(order)
    order.remove(deleted)
    extra_pos = rng.randrange(0, len(order) + 1)
    new: list[Clause] = []
    truth: dict[int, int | None] = {deleted: None}  # body index -> new position
    for pos, idx in enumerate(order[:extra_pos] + [-1] + order[extra_pos:]):
        if idx == -1:
            h, t = rng.choice(FILLER)
            new.append(Clause(str(pos + 1), h, t, pos))
            continue
        src = body[idx]
        text = _perturb_text(src.text, rng) if rng.random() < edit_rate else src.text
        new.append(Clause(str(pos + 1), src.heading, text, pos))
        truth[idx] = pos
    old_body = [Clause(c.number, c.heading, c.text, i) for i, c in enumerate(body)]
    return old_body, new, truth


def _accuracy(pairs, truth) -> float:
    got: dict[int, int | None] = {}
    for p in pairs:
        if p.old is not None:
            got[p.old.index] = p.new.index if p.new is not None else None
    correct = sum(1 for k, v in truth.items() if got.get(k, "missing") == v)
    return correct / len(truth)


def naive_by_number(old: list[Clause], new: list[Clause]):
    from .align import AlignedPair
    by_num = {c.number: c for c in new}
    return [AlignedPair(o, by_num.get(o.number), 1.0) for o in old]


def run(old: list[Clause], seeds: int = 50) -> dict:
    acc_h, acc_n, times = [], [], []
    for s in range(seeds):
        o, n, truth = make_variant(old, s)
        t0 = time.perf_counter()
        pairs = align_clauses(o, n)
        times.append(time.perf_counter() - t0)
        acc_h.append(_accuracy(pairs, truth))
        acc_n.append(_accuracy(naive_by_number(o, n), truth))
    return {
        "seeds": seeds,
        "hungarian_tfidf_mean_accuracy": round(sum(acc_h) / seeds, 4),
        "hungarian_tfidf_min_accuracy": round(min(acc_h), 4),
        "naive_by_number_mean_accuracy": round(sum(acc_n) / seeds, 4),
        "mean_align_ms": round(1000 * sum(times) / seeds, 2),
    }
