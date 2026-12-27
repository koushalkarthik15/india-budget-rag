import pytest
from scraper.parser import PDFParser
from unittest.mock import patch, MagicMock

@patch("scraper.parser._safe_pymupdf4llm_extract")
def test_parser_fallback(mock_to_markdown, tmp_path):
    mock_to_markdown.side_effect = Exception("Simulated crash")

    # Create a dummy PDF parser
    parser = PDFParser()

    # Mock fallback
    with patch.object(parser, "_fallback_text_extraction", return_value="Fallback text") as mock_fallback:
        dummy_path = tmp_path / "test.pdf"
        dummy_path.touch()

        # We also need to mock metadata and tables to prevent real parsing
        with patch.object(parser, "_extract_metadata", return_value={"page_count": 1}), \
             patch.object(parser, "_extract_tables", return_value=[]):

            result = parser.parse_file(dummy_path)

            assert mock_to_markdown.called
            assert mock_fallback.called
            assert result["markdown"] == "Fallback text"

def test_parse_blocks_from_markdown():
    parser = PDFParser()
    md_text = "# Heading 1\n\nSome paragraph text.\n\n| Col 1 | Col 2 |\n|---|---|\n| A | B |\n\nMore text."

    blocks = parser._parse_blocks_from_markdown(md_text)

    assert len(blocks) == 4
    assert blocks[0]["type"] == "heading"
    assert blocks[1]["type"] == "paragraph"
    assert blocks[2]["type"] == "table"
    assert blocks[3]["type"] == "paragraph"
