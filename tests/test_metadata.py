from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scraper.metadata import MetadataExtractor
from scraper.models import DiscoveredDocument


class FakeResponse:
    def __init__(self) -> None:
        self.url = "https://example.gov.in/files/budget-2025.pdf"
        self.status_code = 200
        self.headers = {
            "Content-Type": "application/pdf",
            "Content-Length": "128",
            "Content-Disposition": 'attachment; filename="budget-2025.pdf"',
            "ETag": "abc123",
            "Last-Modified": "Tue, 01 Apr 2025 00:00:00 GMT",
        }


class MetadataExtractorTests(unittest.TestCase):
    def test_builds_structured_download_metadata(self) -> None:
        extractor = MetadataExtractor()
        document = DiscoveredDocument(
            document_id="doc123",
            site_name="Budget Portal",
            site_code="budget_portal",
            url="https://example.gov.in/files/budget-2025.pdf",
            source_page="https://example.gov.in/budget",
            source_page_title="Budget",
            link_text="Budget 2025",
            discovered_at="2026-01-01T00:00:00+00:00",
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            local_path = Path(tmp_dir) / "budget-2025-doc123.pdf"
            local_path.write_bytes(b"x" * 128)

            result = extractor.build_result(
                document,
                status="downloaded",
                response=FakeResponse(),
                local_path=local_path,
                sha256="deadbeef",
            )

            self.assertEqual(result.status, "downloaded")
            self.assertEqual(result.stored_file_name, "budget-2025-doc123.pdf")
            self.assertEqual(result.content_type, "application/pdf")
            self.assertEqual(result.downloaded_bytes, 128)
            self.assertEqual(result.etag, "abc123")


if __name__ == "__main__":
    unittest.main()
