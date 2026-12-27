"""Validation module for downloaded budget documents."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
import hashlib

import filetype
import pymupdf as fitz


class FileValidator:
    """Validates downloaded files for integrity, MIME type, and PDF structure."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.seen_hashes: set[str] = set()

    def validate(self, file_path: Path, file_hash: str | None = None) -> dict[str, Any]:
        """
        Validate a downloaded document.

        Returns a dict with 'is_valid' (bool) and 'reason' (str) if invalid.
        """
        # 1. Integrity Check (Exists and Size)
        if not file_path.exists():
            return {"is_valid": False, "reason": "File does not exist."}

        file_size = file_path.stat().st_size
        if file_size == 0:
            return {"is_valid": False, "reason": "File is empty (0 bytes)."}

        # Optimization: Skip massive files that are highly likely to cause timeouts
        if file_size > 35 * 1024 * 1024:  # 35 MB
            return {
                "is_valid": False,
                "reason": f"File is too large ({file_size / 1024 / 1024:.1f} MB) - likely a heavy scan that will cause timeouts.",
            }

        # 2. Duplicate Check
        if file_hash:
            if file_hash in self.seen_hashes:
                return {
                    "is_valid": False,
                    "reason": f"Duplicate file hash: {file_hash}",
                }
            self.seen_hashes.add(file_hash)

        # 3. MIME Type Check
        try:
            kind = filetype.guess(str(file_path))
            # Some PDFs might not have a strong magic byte depending on generation,
            # but usually filetype handles standard PDFs well.
            if kind is None or kind.mime != "application/pdf":
                # We expect PDFs for the RAG dataset mostly.
                # If they are zip/xlsx, we might not want to parse them as PDF.
                # Since the pipeline specifically parses PDFs, we enforce PDF MIME.
                if file_path.suffix.lower() == ".pdf":
                    return {
                        "is_valid": False,
                        "reason": f"Invalid MIME type for PDF: {kind.mime if kind else 'unknown'}",
                    }
                else:
                    return {
                        "is_valid": False,
                        "reason": "Not a PDF file (skipping parsing).",
                    }
        except Exception as exc:
            self.logger.warning(
                "Failed to guess MIME type for %s: %s", file_path.name, exc
            )

        # 4. Structural PDF Check
        if file_path.suffix.lower() == ".pdf":
            try:
                # 4b. PyMuPDF fast test
                # fitz.open will raise an exception if the file is corrupted or not a real PDF
                with fitz.open(str(file_path)) as doc:
                    if doc.needs_pass:
                        return {"is_valid": False, "reason": "Password required."}
                    if doc.page_count <= 0:
                        return {"is_valid": False, "reason": "PDF has 0 pages."}
                    if doc.page_count > 800:
                        return {
                            "is_valid": False,
                            "reason": f"PDF is too long ({doc.page_count} pages) - will cause timeouts.",
                        }
            except Exception as exc:
                return {"is_valid": False, "reason": f"Corrupted PDF structure: {exc}"}

        return {"is_valid": True, "reason": ""}
