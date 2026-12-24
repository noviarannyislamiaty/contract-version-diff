"""Word-level redline diff."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

TOKEN_RE = re.compile(r"\s+|\w+(?:[’'.,\-]\w+)*|[^\w\s]")


def tokenize(text: str) -> list[str]:
    """Split into words, whitespace runs and punctuation; ''.join(tokens) == text."""
    return TOKEN_RE.findall(text)


@dataclass
class DiffOp:
    op: str   # equal | insert | delete
    text: str

    def to_dict(self) -> dict:
        return {"op": self.op, "text": self.text}


def word_diff(old: str, new: str) -> list[DiffOp]:
    """Word-level diff; consecutive ops of the same kind are merged."""
    a, b = tokenize(old), tokenize(new)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ops: list[DiffOp] = []

    def push(op: str, text: str):
        if not text:
            return
        if ops and ops[-1].op == op:
            ops[-1].text += text
        else:
            ops.append(DiffOp(op, text))

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            push("equal", "".join(a[i1:i2]))
        elif tag == "delete":
            push("delete", "".join(a[i1:i2]))
        elif tag == "insert":
            push("insert", "".join(b[j1:j2]))
        else:  # replace -> delete then insert
            push("delete", "".join(a[i1:i2]))
            push("insert", "".join(b[j1:j2]))
    return ops


def apply_ops(ops: list[DiffOp], side: str) -> str:
    """Rebuild the old ('old') or new ('new') text from diff ops."""
    keep = {"old": {"equal", "delete"}, "new": {"equal", "insert"}}[side]
    return "".join(o.text for o in ops if o.op in keep)


def change_ratio(ops: list[DiffOp]) -> float:
    """Share of non-whitespace characters touched by inserts/deletes (0..1)."""
    changed = sum(len(o.text.strip()) for o in ops if o.op != "equal")
    total = sum(len(o.text.strip()) for o in ops)
    return changed / total if total else 0.0


def word_stats(ops: list[DiffOp]) -> dict:
    words = lambda s: len(re.findall(r"\w+", s))  # noqa: E731
    return {
        "words_inserted": sum(words(o.text) for o in ops if o.op == "insert"),
        "words_deleted": sum(words(o.text) for o in ops if o.op == "delete"),
    }
