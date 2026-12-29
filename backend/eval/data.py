"""Small labelled datasets for measuring retrieval and answer validation. Authored for this repo (synthetic
contracts, hand-labelled questions): they show how the harness works and catch regressions; they are NOT a
benchmark of real-world accuracy. Replace or extend them with your own contracts and questions."""

SERVICES = [
    ("1. Services", "The Supplier shall provide the consulting services described in Schedule A to the Client during the Term."),
    (
        "2. Fees and Payment",
        "The Client shall pay all undisputed invoices within thirty (30) days of receipt. Late payments accrue interest at 1.5% per month. All fees are quoted in US dollars and exclude taxes.",
    ),
    (
        "3. Term",
        "This Agreement begins on the Effective Date and continues for twenty-four (24) months unless terminated earlier under Section 4.",
    ),
    (
        "4. Termination",
        "Either party may terminate this Agreement for convenience upon sixty (60) days written notice. Either party may terminate immediately if the other commits a material breach that is not cured within fifteen (15) days of notice.",
    ),
    (
        "5. Confidentiality",
        "Each party shall keep the other party's Confidential Information secret and use it only for this Agreement. These obligations survive for five (5) years after termination.",
    ),
    (
        "6. Intellectual Property",
        "All deliverables created by the Supplier become the property of the Client upon full payment. The Supplier keeps ownership of its pre-existing tools and methods.",
    ),
    (
        "7. Limitation of Liability",
        "Neither party's aggregate liability under this Agreement shall exceed the fees paid in the twelve (12) months preceding the claim. Neither party is liable for indirect or consequential damages.",
    ),
    (
        "8. Indemnification",
        "The Supplier shall indemnify the Client against third-party claims that the deliverables infringe intellectual property rights.",
    ),
    (
        "9. Data Protection",
        "The Supplier shall process personal data only on the Client's written instructions and shall notify the Client of any data breach within seventy-two (72) hours.",
    ),
    (
        "10. Insurance",
        "The Supplier shall maintain professional liability insurance of at least two million dollars ($2,000,000) throughout the Term.",
    ),
    (
        "11. Governing Law",
        "This Agreement is governed by the laws of the State of Delaware. Disputes shall be resolved by the courts located in Wilmington, Delaware.",
    ),
    (
        "12. Assignment",
        "Neither party may assign this Agreement without the prior written consent of the other party, which shall not be unreasonably withheld.",
    ),
]

NDA = [
    ("1. Purpose", "The parties wish to exchange confidential information to evaluate a possible business relationship between them."),
    (
        "2. Definition of Confidential Information",
        "Confidential Information means all non-public information disclosed by one party to the other, whether oral, written or electronic, that is marked confidential or would reasonably be understood to be confidential.",
    ),
    (
        "3. Exclusions",
        "Confidential Information does not include information that is public, already known to the recipient, independently developed, or lawfully received from a third party.",
    ),
    ("4. Duration", "The confidentiality obligations in this Agreement last for three (3) years from the date of disclosure."),
    (
        "5. Permitted Disclosure",
        "The recipient may disclose Confidential Information to its employees and advisors who need to know it and are bound by equivalent confidentiality duties, or when required by law.",
    ),
    (
        "6. Return of Materials",
        "Within ten (10) days of a written request, the recipient shall return or destroy all Confidential Information and certify that it has done so.",
    ),
    (
        "7. Remedies",
        "The parties agree that a breach may cause irreparable harm and that the disclosing party may seek injunctive relief in addition to other remedies.",
    ),
    ("8. Governing Law", "This Agreement is governed by the laws of England and Wales."),
]

DOCS = {"services": SERVICES, "nda": NDA}

# (document, question, substring that must appear in a retrieved chunk)
ANSWERABLE = [
    ("services", "How many days does the client have to pay an invoice?", "thirty (30) days of receipt"),
    ("services", "What interest is charged on late payments?", "1.5% per month"),
    ("services", "How long is the initial term of the agreement?", "twenty-four (24) months"),
    ("services", "How much notice is needed to terminate for convenience?", "sixty (60) days written notice"),
    ("services", "How long can a material breach be cured before immediate termination?", "fifteen (15) days"),
    ("services", "How long do the confidentiality obligations last after termination?", "five (5) years after termination"),
    ("services", "Who owns the deliverables?", "become the property of the Client"),
    ("services", "What is the cap on liability?", "shall not exceed the fees paid"),
    ("services", "Is the supplier liable for consequential damages?", "indirect or consequential damages"),
    ("services", "What must the supplier indemnify the client against?", "third-party claims"),
    ("services", "How quickly must a data breach be reported?", "seventy-two (72) hours"),
    ("services", "What insurance must the supplier carry?", "professional liability insurance"),
    ("services", "Which state's law governs the agreement?", "State of Delaware"),
    ("services", "Can either party assign the agreement?", "prior written consent"),
    ("services", "In what currency are fees quoted?", "US dollars"),
    ("nda", "What counts as confidential information?", "non-public information"),
    ("nda", "What information is excluded from confidentiality?", "independently developed"),
    ("nda", "How long do the NDA obligations last?", "three (3) years"),
    ("nda", "Who may the recipient share confidential information with?", "employees and advisors"),
    ("nda", "How fast must materials be returned on request?", "ten (10) days"),
    ("nda", "Can the disclosing party get an injunction?", "injunctive relief"),
    ("nda", "What law governs the NDA?", "England and Wales"),
    ("nda", "What is the purpose of the NDA?", "possible business relationship"),
]

# Questions the contract does not answer. The system should refuse them.
UNANSWERABLE = [
    ("services", "What is the capital of France?"),
    ("services", "Who won the football world cup in 2018?"),
    ("services", "What is the warranty period for the deliverables?"),
    ("services", "Does the agreement include a non-compete clause?"),
    ("services", "What are the supplier's working hours and holidays?"),
    ("services", "How do I bake sourdough bread?"),
    ("nda", "What is the price of the consulting services?"),
    ("nda", "Which court has jurisdiction over disputes?"),
    ("nda", "How many employees does the disclosing party have?"),
    ("nda", "Explain quantum entanglement in simple words."),
]

# (answer, [source texts], should_pass_validation, category)
S1 = "The Client shall pay all undisputed invoices within thirty (30) days of receipt. Late payments accrue interest at 1.5% per month."
S2 = "Either party may terminate this Agreement for convenience upon sixty (60) days written notice."
S3 = "Neither party's aggregate liability under this Agreement shall exceed the fees paid in the twelve (12) months preceding the claim."
S4 = "The Supplier shall notify the Client of any data breach within seventy-two (72) hours."
VALIDATION = [
    ("Invoices must be paid within thirty (30) days of receipt [1].", [S1], True, "grounded"),
    ("Late payments accrue interest at 1.5% per month [1].", [S1], True, "grounded"),
    ('The clause states "undisputed invoices within thirty (30) days of receipt" [1].', [S1], True, "grounded"),
    ("Either party may end the Agreement for convenience with sixty (60) days written notice [1].", [S2], True, "grounded"),
    ("Liability is capped at the fees paid in the preceding twelve (12) months [1].", [S3], True, "grounded"),
    ("A data breach must be reported to the Client within seventy-two (72) hours [1].", [S4], True, "grounded"),
    (
        "The Client pays invoices within thirty (30) days of receipt [1]. Late payments accrue interest at 1.5% per month [1].",
        [S1, S2],
        True,
        "grounded",
    ),
    ("Notice of sixty (60) days is required to terminate for convenience [2].", [S1, S2], True, "grounded"),
    ("The document excerpts I retrieved don't answer this.", [S1], True, "refusal"),
    ("Invoices must be paid within forty-five (45) days of receipt [1].", [S1], False, "wrong number (words)"),
    ("Late payments accrue interest at 5% per month [1].", [S1], False, "wrong number (digits)"),
    ("Either party may terminate on ninety (90) days written notice [1].", [S2], False, "wrong number (words)"),
    ("Liability is capped at 200% of fees paid [1].", [S3], False, "invented figure"),
    ('The clause states "payment is due within ten days of the invoice date" [1].', [S1], False, "fabricated quote"),
    ('The contract says "the Supplier shall indemnify the Client for all losses" [1].', [S1], False, "fabricated quote"),
    ("Invoices must be paid within thirty (30) days of receipt [4].", [S1], False, "invalid citation"),
    ("The Supplier must carry cyber insurance of at least five million dollars [1].", [S1], False, "invented fact"),
    ("Disputes are resolved by binding arbitration in London [1].", [S2], False, "invented fact"),
    ("The Client may terminate immediately without notice [2].", [S1, S2], False, "unsupported claim"),
    # Known weakness of a lexical checker: meaning flips with the same words. Expected to be MISSED.
    (
        "Neither party may terminate this Agreement for convenience upon sixty (60) days written notice [1].",
        [S2],
        False,
        "meaning flip (known miss)",
    ),
    ("The Client shall not pay undisputed invoices within thirty (30) days of receipt [1].", [S1], False, "meaning flip (known miss)"),
    (
        "Liability under this Agreement shall exceed the fees paid in the twelve (12) months preceding the claim [1].",
        [S3],
        False,
        "meaning flip (known miss)",
    ),
]
