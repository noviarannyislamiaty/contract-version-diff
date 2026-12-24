"""End-to-end comparison pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .classify import ClauseChange, compare_clauses
from .parser import Clause, parse_file, parse_text
from .playbook import score_all
from .summary import offline_summary


@dataclass
class ComparisonResult:
    title: str
    perspective: str
    old_clauses: list[Clause]
    new_clauses: list[Clause]
    changes: list[ClauseChange]
    summary: dict
    meta: dict = field(default_factory=dict)

    def changed(self) -> list[ClauseChange]:
        return [c for c in self.changes if c.change_type != "unchanged"]

    def to_dict(self, include_unchanged: bool = True) -> dict:
        items = self.changes if include_unchanged else self.changed()
        return {
            "title": self.title,
            "perspective": self.perspective,
            "tool": {"name": "contract-version-diff", "version": __version__},
            "meta": self.meta,
            "clause_counts": {"old": len(self.old_clauses), "new": len(self.new_clauses)},
            "summary": self.summary,
            "changes": [c.to_dict() for c in items],
            "disclaimer": "Automated review aid. Not legal advice.",
        }


def compare_texts(old_text: str, new_text: str, title: str = "Contract comparison",
                  perspective: str = "customer", threshold: float = 0.30) -> ComparisonResult:
    old_c, new_c = parse_text(old_text), parse_text(new_text)
    return _compare(old_c, new_c, title, perspective, threshold, {})


def compare_files(old_path: str | Path, new_path: str | Path, title: str | None = None,
                  perspective: str = "customer", threshold: float = 0.30) -> ComparisonResult:
    old_c, new_c = parse_file(old_path), parse_file(new_path)
    meta = {"old_file": Path(old_path).name, "new_file": Path(new_path).name}
    return _compare(old_c, new_c, title or f"{Path(old_path).stem} vs {Path(new_path).stem}",
                    perspective, threshold, meta)


def _compare(old_c, new_c, title, perspective, threshold, meta) -> ComparisonResult:
    changes = score_all(compare_clauses(old_c, new_c, threshold=threshold), perspective)
    summary = offline_summary(changes, title=title, perspective=perspective)
    meta = dict(meta, generated_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                threshold=threshold)
    return ComparisonResult(title, perspective, old_c, new_c, changes, summary, meta)
