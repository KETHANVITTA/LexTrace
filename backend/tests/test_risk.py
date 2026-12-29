import pytest

from app.services import risk
from app.services.clauses import Clause


def flags(text):
    return {r.key for r in risk.scan_text(text)}


@pytest.mark.parametrize(
    "text,rule",
    [
        ("The Supplier accepts unlimited liability for all damages.", "unlimited_liability"),
        ("Liability under this Agreement is unlimited.", "unlimited_liability"),
        ("The Supplier's liability shall not be limited in any way.", "unlimited_liability"),
        ("The Supplier shall indemnify the Client against any and all claims and losses.", "uncapped_indemnity"),
        ("The Client shall pay liquidated damages of 5% per week of delay.", "liquidated_damages"),
        ("This Agreement shall automatically renew for successive one-year terms.", "auto_renewal"),
        ("Either party may terminate this Agreement at any time without cause.", "termination_convenience"),
        ("The Supplier reserves the right to modify these terms at any time without notice.", "unilateral_change"),
        ("The Contractor shall not directly or indirectly compete with the Company.", "non_compete"),
        ("The Distributor is the sole and exclusive supplier in the territory.", "non_compete"),
        ("All inventions are works made for hire and belong to the Company.", "ip_assignment"),
        ("Disputes shall be settled by binding arbitration.", "arbitration_waiver"),
        ("The Client may withhold payment in its sole discretion.", "sole_discretion"),
        ("These obligations continue in perpetuity.", "perpetual_term"),
    ],
)
def test_rule_triggers(text, rule):
    assert rule in flags(text)


@pytest.mark.parametrize(
    "text",
    [
        "The Client shall pay invoices within thirty (30) days.",
        "Neither party's aggregate liability shall exceed the fees paid in the preceding twelve months.",
        "Either party may terminate this Agreement upon sixty (60) days written notice.",
        "This Agreement is governed by the laws of Delaware.",
    ],
)
def test_ordinary_clauses_are_not_flagged_high(text):
    assert not any(r.severity == "high" for r in risk.scan_text(text))


def test_scan_clauses_orders_by_severity_and_names_the_clause():
    cl = [
        Clause(0, "5", "Renewal", "The term shall automatically renew each year.", 3),
        Clause(1, "9", "Liability", "The Supplier has unlimited liability for losses.", 7),
    ]
    out = risk.scan_clauses(cl)
    assert [f.severity for f in out] == ["high", "medium"]
    assert out[0].clause == "9. Liability" and out[0].page == 7 and "unlimited liability" in out[0].excerpt
