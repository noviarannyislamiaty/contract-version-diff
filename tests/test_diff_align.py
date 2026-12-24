import pytest

from redline.align import align_clauses, detect_moves, longest_increasing_subsequence, mask_numbers, similarity_matrix
from redline.diff import apply_ops, change_ratio, tokenize, word_diff, word_stats
from redline.parser import Clause


def C(num, head, text, i):
    return Clause(num, head, text, i)


def test_tokenize_roundtrip():
    s = "Provider's liability, up to USD 1,000.00 (one thousand) - capped."
    assert "".join(tokenize(s)) == s


def test_diff_reconstructs_both_sides():
    for old, new in [("the quick brown fox", "the slow brown fox jumps"), ("", "added text"),
                     ("removed text", ""), ("A. B, C.", "A. C, B.")]:
        ops = word_diff(old, new)
        assert apply_ops(ops, "old") == old
        assert apply_ops(ops, "new") == new


def test_diff_word_level_ops():
    ops = word_diff("pay within thirty days", "pay within sixty days")
    assert [o.op for o in ops] == ["equal", "delete", "insert", "equal"]
    assert ops[1].text == "thirty" and ops[2].text == "sixty"


def test_identical_text_has_zero_change_ratio():
    assert change_ratio(word_diff("same text", "same text")) == 0.0


def test_change_ratio_bounds():
    r = change_ratio(word_diff("a b c d", "a x c d"))
    assert 0 < r < 1


def test_word_stats():
    s = word_stats(word_diff("one two three", "one four five three"))
    assert s == {"words_inserted": 2, "words_deleted": 1}


def test_mask_numbers():
    assert "NUM" in mask_numbers("USD 1,000 within 30 days") and "30" not in mask_numbers("30")


def test_lis():
    pos = longest_increasing_subsequence([0, 1, 5, 2, 3, 4])
    assert len(pos) == 5 and 2 not in pos
    assert longest_increasing_subsequence([]) == set()


OLD = [C("1", "Payment", "Customer pays invoices within thirty days of receipt.", 0),
       C("2", "Confidentiality", "Each party keeps confidential information secret.", 1),
       C("3", "Governing Law", "This agreement is governed by the laws of Ruritania.", 2)]


def test_similarity_matrix_shape_and_diagonal():
    sim = similarity_matrix(OLD, OLD)
    assert sim.shape == (3, 3)
    assert all(sim[i, i] == pytest.approx(1.0) for i in range(3))


def test_alignment_handles_reorder_and_renumber():
    new = [C("1", "Governing Law", "This agreement is governed by the laws of Freedonia.", 0),
           C("2", "Payment", "Customer pays invoices within sixty days of receipt.", 1),
           C("3", "Confidentiality", "Each party keeps confidential information secret.", 2)]
    pairs = align_clauses(OLD, new)
    mapping = {p.old.heading: p.new.heading for p in pairs}
    assert mapping == {"Payment": "Payment", "Confidentiality": "Confidentiality", "Governing Law": "Governing Law"}


def test_alignment_detects_added_and_deleted():
    new = [OLD[0], OLD[2], C("4", "Audit", "Customer may audit provider records annually.", 2)]
    statuses = sorted(p.status for p in align_clauses(OLD, new))
    assert statuses == ["added", "deleted", "matched", "matched"]


def test_threshold_one_rejects_edited_pairs():
    new = [C("1", "Payment", "Totally different words about money flows.", 0)]
    pairs = align_clauses(OLD[:1], new, threshold=0.99)
    assert {p.status for p in pairs} == {"added", "deleted"}


def test_empty_inputs():
    assert align_clauses([], []) == []
    assert [p.status for p in align_clauses(OLD, [])] == ["deleted"] * 3


def test_deleted_clause_placed_after_predecessor():
    new = [OLD[0], OLD[2]]
    pairs = align_clauses(OLD, new)
    assert [p.status for p in pairs] == ["matched", "deleted", "matched"]


def test_detect_moves_marks_only_out_of_order():
    new = [OLD[2], OLD[0], OLD[1]]
    new = [Clause(c.number, c.heading, c.text, i) for i, c in enumerate(new)]
    pairs = align_clauses(OLD, new)
    moved = detect_moves(pairs)
    assert [pairs[k].old.heading for k in moved] == ["Governing Law"]
