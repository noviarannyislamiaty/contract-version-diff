"""Extract numeric facts (money, percentages, durations, dates) from clause text
and compare them across versions."""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from datetime import date

WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}
UNIT_DAYS = {"hour": 1 / 24, "day": 1, "business day": 1.4, "week": 7, "month": 30, "year": 365}
CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP"}

MONEY_RE = re.compile(
    r"(?:(?P<code>USD|EUR|GBP|SGD|IDR|AUD|CAD)\s?|(?P<sym>[$€£])\s?)"
    r"(?P<amount>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(?P<scale>million|thousand|m|k)\b)?",
    re.IGNORECASE,
)
PERCENT_RE = re.compile(r"(?P<value>\d+(?:\.\d+)?)\s?(?:%|per\s?cent|percent)", re.IGNORECASE)
_WORDNUM = r"(?:[a-z]+(?:-[a-z]+)?)"
DURATION_RE = re.compile(
    rf"\b(?:(?P<word>{_WORDNUM})\s+\((?P<paren>\d+)\)|(?P<digits>\d+)|(?P<wordonly>{_WORDNUM}))"
    r"\s+(?P<unit>business\s+days?|hours?|days?|weeks?|months?|years?)(?:'|’)?\b",
    re.IGNORECASE,
)
DATE_DMY_RE = re.compile(
    r"\b(?P<d>\d{1,2})\s+(?P<m>January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\s+(?P<y>\d{4})\b", re.IGNORECASE)
DATE_MDY_RE = re.compile(
    r"\b(?P<m>January|February|March|April|May|June|July|August|September|October|November|"
    r"December)\s+(?P<d>\d{1,2}),\s*(?P<y>\d{4})\b", re.IGNORECASE)
DATE_ISO_RE = re.compile(r"\b(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})\b")


@dataclass
class NumericFact:
    kind: str          # money | percent | duration | date
    value: float       # normalised comparable value (days for durations, ordinal for dates)
    unit: str          # currency code, '%', duration unit, or 'date'
    text: str          # the matched surface text
    start: int
    end: int
    raw_value: float | None = None  # value in its own unit (e.g. 30 for "30 days")

    def to_dict(self) -> dict:
        return asdict(self)


def word_to_number(word: str) -> int | None:
    word = word.lower()
    if word in WORD_NUMBERS:
        return WORD_NUMBERS[word]
    if "-" in word:
        parts = word.split("-")
        if all(p in WORD_NUMBERS for p in parts):
            return sum(WORD_NUMBERS[p] for p in parts)
    return None


def _overlaps(span, taken):
    return any(span[0] < e and s < span[1] for s, e in taken)


def extract_numbers(text: str) -> list[NumericFact]:
    """Return numeric facts sorted by position. Spans never overlap."""
    facts: list[NumericFact] = []
    taken: list[tuple[int, int]] = []

    def add(fact: NumericFact):
        if not _overlaps((fact.start, fact.end), taken):
            facts.append(fact)
            taken.append((fact.start, fact.end))

    for rx in (DATE_DMY_RE, DATE_MDY_RE, DATE_ISO_RE):
        for m in rx.finditer(text):
            mon = m.group("m")
            month = int(mon) if mon.isdigit() else MONTHS[mon.lower()]
            try:
                d = date(int(m.group("y")), month, int(m.group("d")))
            except ValueError:
                continue
            add(NumericFact("date", float(d.toordinal()), "date", m.group(0), m.start(), m.end(),
                            raw_value=float(d.toordinal())))

    for m in MONEY_RE.finditer(text):
        amount = float(m.group("amount").replace(",", ""))
        scale = (m.group("scale") or "").lower()
        if scale in ("million", "m"):
            amount *= 1_000_000
        elif scale in ("thousand", "k"):
            amount *= 1_000
        code = (m.group("code") or CURRENCY_SYMBOLS.get(m.group("sym") or "", "")).upper()
        add(NumericFact("money", amount, code, m.group(0), m.start(), m.end(), raw_value=amount))

    for m in PERCENT_RE.finditer(text):
        v = float(m.group("value"))
        add(NumericFact("percent", v, "%", m.group(0), m.start(), m.end(), raw_value=v))

    for m in DURATION_RE.finditer(text):
        if m.group("paren"):
            n = int(m.group("paren"))
        elif m.group("digits"):
            n = int(m.group("digits"))
        else:
            n = word_to_number(m.group("wordonly"))
            if n is None:
                continue
        unit = re.sub(r"\s+", " ", m.group("unit").lower()).rstrip("s")
        days = n * UNIT_DAYS[unit]
        add(NumericFact("duration", float(days), unit, m.group(0), m.start(), m.end(), raw_value=float(n)))

    facts.sort(key=lambda f: f.start)
    return facts


@dataclass
class NumericChange:
    kind: str
    old: NumericFact | None
    new: NumericFact | None
    direction: str  # increased | decreased | added | removed

    @property
    def delta(self) -> float | None:
        if self.old and self.new:
            return self.new.value - self.old.value
        return None

    def describe(self) -> str:
        if self.old and self.new:
            return f"{self.kind}: {self.old.text} -> {self.new.text} ({self.direction})"
        if self.new:
            return f"{self.kind}: added {self.new.text}"
        return f"{self.kind}: removed {self.old.text}"  # type: ignore[union-attr]

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "old": self.old.text if self.old else None,
            "new": self.new.text if self.new else None,
            "old_value": self.old.value if self.old else None,
            "new_value": self.new.value if self.new else None,
            "unit": (self.new or self.old).unit,  # type: ignore[union-attr]
            "direction": self.direction,
            "delta": self.delta,
            "description": self.describe(),
        }


def _key(f: NumericFact) -> tuple[str, str]:
    # durations compare across units (30 days vs 1 month), others within unit
    return (f.kind, "" if f.kind == "duration" else f.unit)


def compare_numbers(old_text: str, new_text: str) -> list[NumericChange]:
    """Pair facts of the same kind in order and report changed values.

    Identical facts present in both versions are cancelled first (multiset),
    so inserting an extra "thirty (30) days" elsewhere does not shift pairing.
    """
    old_f, new_f = extract_numbers(old_text), extract_numbers(new_text)
    changes: list[NumericChange] = []
    groups: dict[tuple[str, str], tuple[list, list]] = {}
    for f in old_f:
        groups.setdefault(_key(f), ([], []))[0].append(f)
    for f in new_f:
        groups.setdefault(_key(f), ([], []))[1].append(f)
    for (kind, _), (olds, news) in groups.items():
        olds, news = list(olds), list(news)
        # equal counts: pair by position (keeps "2 -> 1 years, 5 -> 2 years" right);
        # otherwise cancel identical values first so insertions do not shift pairs
        for o in (list(olds) if len(olds) != len(news) else []):
            match = next((n for n in news if n.value == o.value and n.unit == o.unit), None)
            if match is not None:
                olds.remove(o)
                news.remove(match)
        for o, n in zip(olds, news):
            direction = "increased" if n.value > o.value else "decreased" if n.value < o.value else "unchanged"
            if direction != "unchanged" or o.unit != n.unit:
                changes.append(NumericChange(kind, o, n, direction if direction != "unchanged" else "changed"))
        for o in olds[len(news):]:
            changes.append(NumericChange(kind, o, None, "removed"))
        for n in news[len(olds):]:
            changes.append(NumericChange(kind, None, n, "added"))
    changes.sort(key=lambda c: (c.new or c.old).start)  # type: ignore[union-attr]
    return changes
