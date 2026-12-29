from app.services.chunking import MAX_TOKENS, approx_tokens, chunk_blocks, looks_like_header
from app.services.extract import Block


def test_header_detection():
    assert looks_like_header("1. Payment Terms")
    assert looks_like_header("ARTICLE IV - TERM")
    assert looks_like_header("LIMITATION OF LIABILITY")
    assert not looks_like_header("The Client shall pay all invoices within thirty days of receipt.")


def test_small_document_is_one_chunk_with_metadata():
    blocks = [Block(1, "1. Payment Terms"), Block(1, "Pay within 30 days.")]
    chunks = chunk_blocks(blocks)
    assert len(chunks) == 1
    assert chunks[0].page == 1
    assert chunks[0].section == "1. Payment Terms"


def test_long_document_respects_size_and_overlap():
    words = " ".join(f"word{i}" for i in range(3000))
    blocks = [Block(1, "1. Scope"), Block(1, words)]
    chunks = chunk_blocks(blocks)
    assert len(chunks) > 3
    assert all(c.tokens <= MAX_TOKENS + 5 for c in chunks)
    # consecutive chunks share overlapping text
    for a, b in zip(chunks, chunks[1:], strict=False):
        tail = a.text.split()[-20:]
        assert " ".join(tail) in b.text
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_section_header_and_page_follow_content():
    blocks = [
        Block(1, "1. Payment Terms"),
        Block(1, "x " * 450),
        Block(2, "2. Termination"),
        Block(2, "y " * 450),
    ]
    chunks = chunk_blocks(blocks)
    assert chunks[0].section == "1. Payment Terms"
    assert any(c.section == "2. Termination" and c.page == 2 for c in chunks)


def test_empty_input():
    assert chunk_blocks([]) == []
    assert approx_tokens("") >= 0
