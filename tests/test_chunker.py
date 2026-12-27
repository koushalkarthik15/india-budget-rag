import pytest
from scraper.chunker import DocumentChunker

def test_chunker_heading_split():
    chunker = DocumentChunker(max_tokens=100)

    parsed_data = {
        "document_id": "doc123",
        "metadata": {},
        "blocks": [
            {"type": "heading", "content": "# Overview"},
            {"type": "paragraph", "content": "This is the overview."},
            {"type": "heading", "content": "## Financials"},
            {"type": "paragraph", "content": "These are the financials."},
        ]
    }

    chunks = chunker.chunk_document(parsed_data)

    assert len(chunks) == 2
    assert chunks[0]["heading"] == "# Overview"
    assert chunks[1]["heading"] == "## Financials"

def test_chunker_preserves_tables():
    # Set max tokens very low to force a split
    chunker = DocumentChunker(max_tokens=10)

    parsed_data = {
        "document_id": "doc123",
        "metadata": {},
        "blocks": [
            {"type": "paragraph", "content": "Short text."},
            {"type": "table", "content": "| this | is | a | huge | table | that | exceeds | the | token | limit | by | a | lot |"},
        ]
    }

    chunks = chunker.chunk_document(parsed_data)

    # It should split into 2 chunks because the table exceeds the limit of the first chunk,
    # but the table itself should remain in exactly 1 chunk despite exceeding max_tokens
    assert len(chunks) == 2
    assert chunks[0]["content"] == "Short text."
    assert chunks[1]["content"] == "| this | is | a | huge | table | that | exceeds | the | token | limit | by | a | lot |"
