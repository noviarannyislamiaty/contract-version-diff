"""Contract Redline Diff & Change Summary.

Compare two versions of a contract clause by clause: parse, align (even when
clauses move or are renumbered), word-level redline, classify, score
materiality against a playbook, and summarise.

Not legal advice. Output is a review aid for a qualified human reviewer.
"""

__version__ = "1.0.0"

from .pipeline import compare_texts, compare_files  # noqa: E402,F401
