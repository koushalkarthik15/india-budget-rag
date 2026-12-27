"""PDF Parser for converting budget documents to structured Markdown, JSON, and Tables."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pymupdf as fitz

# Suppress C-level MuPDF spam for corrupted OCR fonts
try:
    fitz.TOOLS.mupdf_display_errors(False)
except Exception:
    pass

def _safe_pymupdf4llm_extract(path_str: str) -> str:
    """Helper function to extract markdown instantly using native PyMuPDF without any heavy machine learning."""
    import pymupdf as fitz

    # Disable C-level spam
    try:
        fitz.TOOLS.mupdf_display_errors(False)
    except Exception:
        pass

    text = ""
    with fitz.open(path_str) as doc:
        for page in doc:
            try:
                # Use native markdown extraction if the PyMuPDF version supports it
                text += page.get_text("markdown") + "\n\n"
            except Exception:
                # Fallback to standard text extraction
                text += page.get_text("text") + "\n\n"

    return text

from scraper.utils import ensure_directory


class PDFParser:
    """Parses downloaded budget PDFs into Markdown, JSON metadata, and CSV tables."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def parse_file(self, pdf_path: str | Path, manifest_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        """Convert a PDF into structured JSON containing metadata, markdown, tables, and blocks."""
        path = Path(pdf_path)
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {path}")

        self.logger.info("Parsing PDF: %s", path.name)

        self.logger.info("  -> Step 1: Extracting Native Metadata...")
        native_metadata = self._extract_metadata(path)

        self.logger.info("  -> Step 2: Extracting Markdown...")
        md_text = self._extract_markdown(path)

        self.logger.info("  -> Step 3: Extracting Tables...")
        tables = self._extract_tables(path)

        self.logger.info("  -> Step 4: Extracting Blocks...")
        blocks = self._parse_blocks_from_markdown(md_text)

        # Merge metadata
        combined_metadata = {**(manifest_metadata or {}), **native_metadata}
        combined_metadata["table_count"] = len(tables)

        return {
            "document_id": path.stem,
            "metadata": combined_metadata,
            "markdown": md_text,
            "blocks": blocks,
            "tables": tables, # List of list of lists (rows/cols)
        }

    def _extract_markdown(self, path: Path) -> str:
        """Extract markdown using pymupdf4llm with a fallback to standard PyMuPDF."""
        try:
            return _safe_pymupdf4llm_extract(str(path))
        except Exception as exc:
            self.logger.warning("pymupdf4llm failed for %s, falling back to PyMuPDF text extraction: %s", path.name, exc)
            return self._fallback_text_extraction(path)

    def _fallback_text_extraction(self, path: Path) -> str:
        """Basic text extraction if the LLM-ready markdown parser fails."""
        text_blocks = []
        try:
            with fitz.open(str(path)) as doc:
                for page in doc:
                    text = page.get_text("text")
                    if text:
                        text_blocks.append(text)
            return "\n\n".join(text_blocks)
        except Exception as exc:
            self.logger.error("Fallback text extraction failed for %s: %s", path.name, exc)
            return ""

    def _extract_tables(self, path: Path) -> list[list[list[str | None]]]:
        """Extract tables using PyMuPDF for high-speed, low-memory extraction."""
        extracted_tables = []
        try:
            with fitz.open(str(path)) as doc:
                for page in doc:
                    tables = page.find_tables()
                    for tab in tables.tables:
                        cleaned_table = []
                        for row in tab.extract():
                            cleaned_row = [cell.strip().replace("\n", " ") if isinstance(cell, str) else cell for cell in row]
                            cleaned_table.append(cleaned_row)
                        if cleaned_table:
                            extracted_tables.append(cleaned_table)
        except Exception as exc:
            self.logger.warning("Table extraction failed for %s: %s", path.name, exc)
        return extracted_tables

    def _extract_metadata(self, path: Path) -> dict[str, Any]:
        """Extract native PDF metadata using PyMuPDF."""
        try:
            with fitz.open(str(path)) as doc:
                return {
                    "page_count": doc.page_count,
                    "title": doc.metadata.get("title", ""),
                    "author": doc.metadata.get("author", ""),
                    "creation_date": doc.metadata.get("creationDate", ""),
                    "mod_date": doc.metadata.get("modDate", ""),
                }
        except Exception as exc:
            self.logger.warning("Failed to extract metadata for %s: %s", path.name, exc)
            return {"page_count": 0}

    def _parse_blocks_from_markdown(self, markdown_text: str) -> list[dict[str, str]]:
        """
        Split a markdown string into structural blocks: Headings, Tables, Paragraphs.
        """
        blocks: list[dict[str, str]] = []
        lines = markdown_text.splitlines()
        current_block: list[str] = []
        current_type = "paragraph"

        def flush_block():
            if not current_block:
                return
            text = "\n".join(current_block).strip()
            if text:
                blocks.append({"type": current_type, "content": text})
            current_block.clear()

        in_table = False

        for line in lines:
            stripped = line.strip()

            if stripped.startswith("#"):
                flush_block()
                blocks.append({"type": "heading", "content": stripped})
                current_type = "paragraph"
                continue

            if stripped.startswith("|") and stripped.endswith("|"):
                if not in_table:
                    flush_block()
                    in_table = True
                    current_type = "table"
                current_block.append(line)
            else:
                if in_table:
                    flush_block()
                    in_table = False
                    current_type = "paragraph"

                if stripped == "":
                    flush_block()
                else:
                    current_block.append(line)

        flush_block()
        return blocks
