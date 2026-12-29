import pytest

from app.services.clauses import split_clauses
from app.services.compare import compare_clauses, counts, key_changes, word_diff
from app.services.extract import Block

A = [
    Block(1, "SERVICES AGREEMENT"),
    Block(1, "1. Payment Terms"),
    Block(1, "The Client shall pay all invoices within thirty (30) days of receipt."),
    Block(1, "2. Termination"),
    Block(1, "Either party may terminate on sixty (60) days written notice."),
    Block(2, "3. Confidentiality"),
    Block(2, "Each party keeps information secret for five years."),
    Block(2, "4. Governing Law"),
    Block(2, "This Agreement is governed by the laws of Delaware."),
]
B = [
    Block(1, "SERVICES AGREEMENT"),
    Block(1, "1. Payment Terms"),
    Block(1, "The Client shall pay all invoices within forty-five (45) days of receipt."),
    Block(1, "2. Term and Termination"),
    Block(1, "Either party may terminate on ninety (90) days written notice."),
    Block(2, "3. Limitation of Liability"),
    Block(2, "Liability is unlimited for data breaches."),
    Block(2, "4. Governing Law"),
    Block(2, "This Agreement is governed by the laws of Delaware."),
]


def rows():
    return compare_clauses(split_clauses(A), split_clauses(B))


def test_split_numbered_clauses_with_headings():
    cl = split_clauses(A)
    assert [(c.number, c.label) for c in cl] == [
        (None, "SERVICES AGREEMENT"),
        ("1", "Payment Terms"),
        ("2", "Termination"),
        ("3", "Confidentiality"),
        ("4", "Governing Law"),
    ]
    assert "thirty" in cl[1].text and cl[1].page == 1 and cl[3].page == 2


def test_split_docx_style_headings_and_article_numbers():
    cl = split_clauses(
        [
            Block(None, "Fees", is_heading=True),
            Block(None, "Pay within 30 days."),
            Block(None, "ARTICLE IV Term"),
            Block(None, "Two years."),
        ]
    )
    assert [c.label for c in cl] == ["Fees", "Term"] and cl[1].number == "IV"


def test_split_handles_text_before_any_heading_and_empty():
    assert split_clauses([]) == []
    cl = split_clauses([Block(1, "some preamble words here that are lowercase and long enough to not be a heading")])
    assert len(cl) == 1 and cl[0].number is None


def test_statuses_and_counts():
    r = rows()
    assert [x.status for x in r] == ["unchanged", "modified", "modified", "added", "removed", "unchanged"]
    assert counts(r) == {"unchanged": 2, "modified": 2, "added": 1, "removed": 1}


def test_renamed_clause_still_matches_its_counterpart():
    r = rows()[2]
    assert r.status == "modified" and r.label == "Term and Termination" and r.number_a == "2"


def test_numeric_changes_are_extracted():
    r = rows()
    assert r[1].changes == ["thirty (30) days \u2192 forty-five (45) days"]
    assert r[2].changes == ["sixty (60) days \u2192 ninety (90) days"]


def test_new_risky_clause_is_marked_high_impact():
    added = rows()[3]
    assert added.status == "added" and added.impact == "high"


def test_key_changes_are_plain_language_and_traceable():
    kc = key_changes(rows())
    assert kc[0] == "1. Payment Terms: thirty (30) days \u2192 forty-five (45) days"
    assert "3. Limitation of Liability: new clause added" in kc and "3. Confidentiality: clause removed" in kc


def test_segments_flag_only_the_changed_words():
    r = rows()[1]
    changed_b = [s["text"] for s in r.segments_b if s["changed"]]
    assert changed_b and "45" in changed_b[0] and all("thirty" not in s["text"] for s in r.segments_b)


def test_identical_documents_have_no_changes():
    r = compare_clauses(split_clauses(A), split_clauses(A))
    assert all(x.status == "unchanged" for x in r) and key_changes(r) == []


def test_everything_added_or_removed_when_one_side_is_empty():
    assert [x.status for x in compare_clauses([], split_clauses(B))] == ["added"] * 5
    assert [x.status for x in compare_clauses(split_clauses(A), [])] == ["removed"] * 5


def test_reordered_clauses_still_match():
    a = split_clauses(A)
    b = split_clauses([A[0], *A[5:], *A[1:5]])
    assert all(x.status in ("unchanged",) for x in compare_clauses(a, b))


@pytest.mark.parametrize(
    "a,b,expected",
    [
        ("pay within 30 days", "pay within 45 days", ["30 days \u2192 45 days"]),
        ("fee is $1,000 per month", "fee is $2,500 per month", ["$1,000 per \u2192 $2,500 per"]),
        ("term of one year", "term of three years", ["one year \u2192 three years"]),
    ],
)
def test_word_diff_numeric_phrases(a, b, expected):
    assert word_diff(a, b)[2] == expected


def test_word_diff_non_numeric_goes_to_edits():
    sa, sb, nums, edits = word_diff("either party may terminate", "either party shall terminate")
    assert nums == [] and edits == ["\u201cmay\u201d \u2192 \u201cshall\u201d"]
