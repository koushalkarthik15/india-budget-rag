"""High-level orchestration for Selenium discovery and manifest writing."""

from __future__ import annotations

import logging

from scraper.crawler import GenericCrawler
from scraper.manifest import ManifestGenerator
from scraper.models import PipelineSummary, SiteConfig


class ScraperPipeline:
    """Run the manifest-only crawler workflow for a configured site."""

    def __init__(self, config: SiteConfig, logger: logging.Logger | None = None) -> None:
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.crawler = GenericCrawler(config, logger=self.logger)
        self.manifest = ManifestGenerator(config.output, logger=self.logger)

    def run(self, *, limit: int | None = None) -> PipelineSummary:
        """Execute discovery and write the manifest without downloading files."""

        documents = self.crawler.discover_documents()
        if limit is not None:
            documents = documents[:limit]
            self.logger.info("Applied limit=%s; proceeding with %s documents.", limit, len(documents))

        self.manifest.write(documents)
        return PipelineSummary(
            site_name=self.config.site_name,
            discovered_count=len(documents),
            downloaded_count=0,
            skipped_count=0,
            failed_count=0,
            manifest_csv=self.config.output.manifest_csv,
            manifest_jsonl=self.config.output.manifest_jsonl,
            metadata_csv=None,
            metadata_jsonl=None,
        )
