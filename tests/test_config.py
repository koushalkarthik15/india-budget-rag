from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scraper.config import load_site_config


class LoadSiteConfigTests(unittest.TestCase):
    def test_loads_yaml_and_resolves_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            config_path = root / "configs" / "site.yaml"
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(
                """
site_name: "Union Budget"
site_code: "union_budget"
crawl:
  start_urls:
    - "https://example.gov.in/budget"
  allowed_extensions:
    - ".pdf"
    - ".xls"
download:
  output_dir: "data/downloads"
output:
  manifest_csv: "data/manifests/manifest.csv"
  manifest_jsonl: "data/manifests/manifest.jsonl"
  metadata_csv: "data/metadata/downloads.csv"
  metadata_jsonl: "data/metadata/downloads.jsonl"
                """.strip(),
                encoding="utf-8",
            )

            config = load_site_config(config_path, runtime_base_dir=root)

            self.assertEqual(config.site_name, "Union Budget")
            self.assertEqual(config.site_code, "union_budget")
            self.assertEqual(config.download.output_dir, (root / "data" / "downloads").resolve())
            self.assertEqual(config.crawl.allowed_extensions, (".pdf", ".xls"))


if __name__ == "__main__":
    unittest.main()
