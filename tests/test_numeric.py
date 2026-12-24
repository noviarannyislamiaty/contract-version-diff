import pytest

from redline.numeric import compare_numbers, extract_numbers, word_to_number


def test_word_to_number():
    cases = {"thirty": 30, "forty-five": 45, "seventy-two": 72, "twelve": 12, "banana": None}
    assert {w: word_to_number(w) for w in cases} == cases


def test_money_formats():
    cases = {"USD 120,000": (120000, "USD"), "$2.5 million": (2_500_000, "USD"),
             "EUR 750": (750, "EUR"), "£10k": (10_000, "GBP")}
    for text, (amount, unit) in cases.items():
        f = extract_numbers(f"fee of {text} payable")[0]
        assert (f.kind, f.value, f.unit) == ("money", amount, unit), text


def test_durations():
    cases = [("thirty (30) days", 30, "day", 30), ("twelve (12) months", 360, "month", 12),
             ("ninety (90) days'", 90, "day", 90), ("ten business days", 14, "business day", 10)]
    for text, days, unit, raw in cases:
        f = [x for x in extract_numbers(f"within {text} notice") if x.kind == "duration"][0]
        assert f.unit == unit and f.raw_value == raw and f.value == pytest.approx(days), text


def test_hours_duration():
    f = extract_numbers("within forty-eight (48) hours")[0]
    assert f.unit == "hour" and f.value == pytest.approx(2.0)


def test_date_formats_equal():
    values = set()
    for text in ["1 March 2026", "March 1, 2026", "2026-03-01"]:
        f = extract_numbers(f"effective {text}.")[0]
        assert f.kind == "date"
        values.add(f.value)
    assert len(values) == 1


def test_percent():
    f = extract_numbers("interest at 1.5% per month")[0]
    assert f.kind == "percent" and f.value == 1.5


def test_no_overlap_money_and_plain_number():
    facts = extract_numbers("USD 2,000,000 for 30 days")
    assert [f.kind for f in facts] == ["money", "duration"]


def test_no_mid_word_duration_match():
    assert extract_numbers("within the year") == []


def test_compare_decrease_and_increase():
    ch = compare_numbers("pay within 45 days, fee USD 100", "pay within 15 days, fee USD 200")
    d = {c.kind: c.direction for c in ch}
    assert d == {"duration": "decreased", "money": "increased"}


def test_compare_ignores_unchanged():
    assert compare_numbers("30 days and USD 5", "30 days and USD 5") == []


def test_compare_positional_when_counts_equal():
    ch = compare_numbers("two (2) years then five (5) years", "one (1) year then two (2) years")
    assert [(c.old.raw_value, c.new.raw_value) for c in ch] == [(2, 1), (5, 2)]


def test_compare_cancels_identical_when_counts_differ():
    ch = compare_numbers("term of 12 months", "term of 12 months, renewing for 12 months with 60 days notice")
    assert all(c.direction == "added" for c in ch)
    assert len(ch) == 2


def test_compare_removed():
    ch = compare_numbers("insurance of USD 2,000,000", "")
    assert ch[0].direction == "removed" and ch[0].to_dict()["new"] is None


def test_duration_compares_across_units():
    ch = compare_numbers("notice of 1 month", "notice of 60 days")
    assert ch[0].direction == "increased"


def test_change_to_dict_fields():
    d = compare_numbers("USD 10", "USD 5")[0].to_dict()
    assert d["delta"] == -5 and d["unit"] == "USD" and "->" in d["description"]
