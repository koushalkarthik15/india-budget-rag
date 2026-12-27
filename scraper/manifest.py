"""Manifest generation for discovered documents."""

from __future__ import annotations

import logging
from typing import Sequence

from scraper.metadata import RecordWriter
from scraper.models import DiscoveredDocument, OutputConfig
from scraper.utils import utcnow_iso


class ManifestGenerator:
    """Build and persist discovery manifests."""

    def __init__(self, output: OutputConfig, logger: logging.Logger | None = None) -> None:
        self.output = output
        self.logger = logger or logging.getLogger(__name__)
        self.writer = RecordWriter()

    def build_rows(self, documents: Sequence[DiscoveredDocument]) -> list[dict[str, object]]:
        """Convert discovered documents into manifest rows."""

        generated_at = utcnow_iso()
        return [
            {
                "manifest_generated_at": generated_at,
                "document_id": document.document_id,
                "title": document.title,
                "url": document.url,
                "extension": document.extension,
                "year": document.year,
                "document_type": document.document_type,
                "state": document.state,
                "source_page": document.source_page,
                "source_page_title": document.source_page_title,
                "discovered_at": document.discovered_at,
            }
            for document in documents
        ]

    def write(self, documents: Sequence[DiscoveredDocument]) -> None:
        """Write the manifest in CSV and optional JSONL formats."""

        rows = self.build_rows(documents)
        self.writer.write(
            rows,
            csv_path=self.output.manifest_csv,
            jsonl_path=self.output.manifest_jsonl,
        )
        self.logger.info("Wrote manifest with %s discovered documents.", len(rows))
