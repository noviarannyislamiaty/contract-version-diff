"""Align clauses across two versions, robust to moves and renumbering.

Similarity = TF-IDF cosine over clause heading + text (numbers masked so that
changed amounts do not break matching). The assignment is solved globally with
the Hungarian algorithm (scipy.optimize.linear_sum_assignment); pairs below a
similarity threshold are rejected and become added / deleted clauses.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .parser import Clause

DEFAULT_THRESHOLD = 0.30
HEADING_WEIGHT = 0.25


def mask_numbers(text: str) -> str:
    text = re.sub(r"\d[\d,\.]*", " NUM ", text)
    return text


def _prep(c: Clause) -> str:
    return mask_numbers(f"{c.heading} {c.heading} {c.text}".lower())


@dataclass
class AlignedPair:
    old: Clause | None
    new: Clause | None
    similarity: float

    @property
    def status(self) -> str:
        if self.old is None:
            return "added"
        if self.new is None:
            return "deleted"
        return "matched"


def similarity_matrix(old: list[Clause], new: list[Clause]) -> np.ndarray:
    """Combined word TF-IDF (1-2 grams) and heading similarity, shape (len(old), len(new))."""
    if not old or not new:
        return np.zeros((len(old), len(new)))
    docs = [_prep(c) for c in old] + [_prep(c) for c in new]
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"(?u)\b\w+\b")
    X = vec.fit_transform(docs)
    text_sim = cosine_similarity(X[: len(old)], X[len(old):])
    head_sim = np.zeros_like(text_sim)
    for i, o in enumerate(old):
        for j, n in enumerate(new):
            if o.heading and n.heading:
                head_sim[i, j] = 1.0 if o.heading.lower() == n.heading.lower() else 0.0
            elif o.number == n.number == "preamble":
                head_sim[i, j] = 1.0
    return (1 - HEADING_WEIGHT) * text_sim + HEADING_WEIGHT * head_sim


def align_clauses(old: list[Clause], new: list[Clause], threshold: float = DEFAULT_THRESHOLD) -> list[AlignedPair]:
    """Return aligned pairs ordered by position in the new version, with
    deleted clauses inserted after their nearest preceding matched clause."""
    sim = similarity_matrix(old, new)
    matched: dict[int, tuple[int, float]] = {}  # old_idx -> (new_idx, sim)
    if sim.size:
        rows, cols = linear_sum_assignment(-sim)
        for r, c in zip(rows, cols):
            if sim[r, c] >= threshold:
                matched[int(r)] = (int(c), float(sim[r, c]))
    new_to_old = {c: (r, s) for r, (c, s) in matched.items()}

    pairs: list[AlignedPair] = []
    for j, n in enumerate(new):
        if j in new_to_old:
            r, s = new_to_old[j]
            pairs.append(AlignedPair(old[r], n, s))
        else:
            pairs.append(AlignedPair(None, n, 0.0))

    # place deleted clauses after the pair holding the previous old clause
    for i, o in enumerate(old):
        if i in matched:
            continue
        insert_at = 0
        for k, p in enumerate(pairs):
            if p.old is not None and p.old.index < i:
                insert_at = k + 1
        pairs.insert(insert_at, AlignedPair(o, None, 0.0))
    return pairs


def longest_increasing_subsequence(seq: list[int]) -> set[int]:
    """Return the positions (in ``seq``) of one longest strictly increasing subsequence."""
    if not seq:
        return set()
    import bisect

    tails: list[int] = []
    tails_pos: list[int] = []
    prev = [-1] * len(seq)
    for i, v in enumerate(seq):
        k = bisect.bisect_left(tails, v)
        if k == len(tails):
            tails.append(v)
            tails_pos.append(i)
        else:
            tails[k] = v
            tails_pos[k] = i
        prev[i] = tails_pos[k - 1] if k > 0 else -1
    out, i = set(), tails_pos[-1]
    while i != -1:
        out.add(i)
        i = prev[i]
    return out


def detect_moves(pairs: list[AlignedPair]) -> set[int]:
    """Indices (into ``pairs``) of matched clauses whose relative order changed.

    Matched pairs are listed in new-document order; the longest increasing run
    of old indices stays in place, everything else is reported as moved.
    """
    matched_idx = [k for k, p in enumerate(pairs) if p.status == "matched"]
    old_order = [pairs[k].old.index for k in matched_idx]  # type: ignore[union-attr]
    keep = longest_increasing_subsequence(old_order)
    return {matched_idx[pos] for pos in range(len(matched_idx)) if pos not in keep}
