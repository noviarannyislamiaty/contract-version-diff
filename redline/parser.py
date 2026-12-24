"""Split a contract (txt / markdown / docx) into numbered clauses."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# "12.", "12.3", "## 4.", "Clause 7.", "Section 2.1" at the start of a line
CLAUSE_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:(?:clause|section|article)\s+)?(\d+(?:\.\d+)*)\.?\s+(\S.*)$",
    re.IGNORECASE,
)
# A heading is a short leading phrase ending in a period: "Fees and Payment."
HEADING_RE = re.compile(r"^([A-Z][A-Za-z&/,'\- ]{1,60}?)\.\s+(.*)$", re.DOTALL)


@dataclass
class Clause:
    """One numbered clause (or the unnumbered preamble)."""

    number: str
    heading: str
    text: str
    index: int  # position within the document (0-based)
    level: int = 1
    meta: dict = field(default_factory=dict)

    @property
    def full_text(self) -> str:
        return f"{self.heading}. {self.text}" if self.heading else self.text

    @property
    def label(self) -> str:
        if self.number == "preamble":
            return "Preamble"
        return f"{self.number} {self.heading}".strip()

    def to_dict(self) -> dict:
        return {
            "number": self.number,
            "heading": self.heading,
            "text": self.text,
            "index": self.index,
            "level": self.level,
        }


def _split_heading(body: str) -> tuple[str, str]:
    m = HEADING_RE.match(body)
    if m and len(m.group(1).split()) <= 6:
        return m.group(1).strip(), m.group(2).strip()
    return "", body.strip()


def _normalise_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def parse_text(text: str, include_preamble: bool = True) -> list[Clause]:
    """Parse plain text / markdown into clauses.

    A clause starts on a line beginning with a clause number. Following lines
    without a number are appended to the current clause. Text before the first
    numbered clause becomes the ``preamble`` (title lines starting with ``#``
    or written in capitals are dropped).
    """
    clauses: list[Clause] = []
    preamble: list[str] = []
    current: dict | None = None

    def flush():
        nonlocal current
        if current is not None:
            body = _normalise_ws(" ".join(current["lines"]))
            heading, rest = _split_heading(body)
            clauses.append(
                Clause(
                    number=current["number"],
                    heading=heading,
                    text=rest,
                    index=0,
                    level=current["number"].count(".") + 1,
                )
            )
            current = None

    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = CLAUSE_RE.match(line)
        if m:
            flush()
            current = {"number": m.group(1), "lines": [m.group(2)]}
        elif current is not None:
            current["lines"].append(line)
        else:
            if line.startswith("#") or (line.isupper() and len(line) < 120):
                continue  # document title
            if not preamble and len(line) < 100 and not line.rstrip().endswith((".", ":", ";")):
                continue  # first short line without final punctuation = title
            preamble.append(line)
    flush()

    out: list[Clause] = []
    if include_preamble and preamble:
        out.append(Clause("preamble", "", _normalise_ws(" ".join(preamble)), 0, 0))
    out.extend(clauses)
    for i, c in enumerate(out):
        c.index = i
    return out


def read_docx_text(path: str | Path) -> str:
    """Return the paragraphs of a .docx file joined by newlines (needs python-docx)."""
    try:
        import docx  # type: ignore
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError("python-docx is required to read .docx files: pip install python-docx") from exc
    document = docx.Document(str(path))
    return "\n".join(p.text for p in document.paragraphs)


def load_text(path: str | Path) -> str:
    path = Path(path)
    if path.suffix.lower() == ".docx":
        return read_docx_text(path)
    return path.read_text(encoding="utf-8")


def parse_file(path: str | Path, include_preamble: bool = True) -> list[Clause]:
    return parse_text(load_text(path), include_preamble=include_preamble)
