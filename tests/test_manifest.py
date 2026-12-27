from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from scraper.manifest import ManifestGenerator
from scraper.models import DiscoveredDocument, OutputConfig


class ManifestGeneratorTests(unittest.TestCase):
    def test_writes_csv_and_jsonl_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            output = OutputConfig(
                manifest_csv=root / "manifest.csv",
                manifest_jsonl=root / "manifest.jsonl",
            )
            generator = ManifestGenerator(output)
            documents = [
                DiscoveredDocument(
                    document_id="doc001",
                    site_name="Budget Portal",
                    site_code="budget_portal",
                    url="https://example.gov.in/files/doc1.pdf",
                    source_page="https://example.gov.in/budget",
                    link_text="Doc 1",
                    discovered_at="2026-01-01T00:00:00+00:00",
                )
            ]

            generator.write(documents)

            frame = pd.read_csv(output.manifest_csv)
            jsonl_lines = output.manifest_jsonl.read_text(encoding="utf-8").strip().splitlines()

            self.assertEqual(len(frame), 1)
            self.assertEqual(frame.loc[0, "document_id"], "doc001")
            self.assertEqual(len(jsonl_lines), 1)


if __name__ == "__main__":
    unittest.main()
