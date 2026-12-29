from app.services.validation import NO_ANSWER, best_passage, validate

SRC = ["The Client shall pay all undisputed invoices within thirty (30) days of receipt. Late payments accrue interest at 1.5% per month."]


def test_grounded_answer_is_high_confidence():
    v = validate("Invoices must be paid within thirty (30) days of receipt [1]. Late payments accrue interest at 1.5% per month [1].", SRC)
    assert v.confidence >= 0.75 and not v.low_confidence
    assert v.cited_ids == [1]
    assert not (v.unsupported_sentences or v.unverified_quotes or v.ungrounded_numbers)


def test_verbatim_quote_passes_despite_case_and_punctuation():
    v = validate('The clause says "the client shall pay ALL undisputed invoices within thirty (30) days" [1].', SRC)
    assert not v.unverified_quotes and not v.low_confidence


def test_fabricated_number_is_flagged():
    v = validate("Late payments accrue interest at 5% per month [1].", SRC)
    assert "5%" in v.ungrounded_numbers
    assert v.low_confidence and v.confidence <= 0.6


def test_fabricated_quote_is_flagged():
    v = validate('The contract says "all disputes go to binding arbitration in Delaware" [1].', SRC)
    assert v.unverified_quotes and v.low_confidence


def test_invalid_citation_is_flagged():
    v = validate("Invoices must be paid within thirty days of receipt [3].", SRC)
    assert v.invalid_citations == [3] and v.low_confidence


def test_unsupported_claim_is_flagged():
    v = validate("The Supplier must deliver goods by air freight within two weeks [1].", SRC)
    assert v.unsupported_sentences and v.low_confidence


def test_uncited_but_supported_scores_below_cited():
    sentence = "The Client shall pay all undisputed invoices within thirty (30) days of receipt"
    cited = validate(f"{sentence} [1].", SRC)
    uncited = validate(f"{sentence}.", SRC)
    assert uncited.confidence < cited.confidence
    assert uncited.uncited_sentences


def test_no_answer_reply_is_not_penalised():
    v = validate(NO_ANSWER, SRC)
    assert v.confidence == 1.0 and not v.low_confidence


def test_amount_with_commas_matches_context():
    v = validate("The fee is $12,500 [1].", ["The fee is $12,500 payable annually."])
    assert not v.ungrounded_numbers


def test_best_passage_picks_the_relevant_sentence():
    text = "The Client shall pay invoices within thirty days. Either party may terminate on sixty days notice. Liability is capped."
    assert "sixty" in best_passage(text, "termination notice period")
    assert "thirty" in best_passage(text, "when are invoices paid")
