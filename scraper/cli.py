"""Command-line entry point for Selenium manifest generation."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from scraper.config import load_site_config
from scraper.logging_utils import configure_logging
from scraper.pipeline import ScraperPipeline


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""

    parser = argparse.ArgumentParser(
        description="Crawl a site with Selenium and save discovered document metadata to manifest.csv."
    )
    parser.add_argument("--config", required=True, help="Path to a YAML site configuration.")
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional cap on the number of discovered documents to save.",
    )
    parser.add_argument(
        "--log-level",
        default=None,
        help="Override the configured log level for this run.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the configured Selenium crawler."""

    args = build_parser().parse_args(argv)
    config = load_site_config(args.config, runtime_base_dir=Path.cwd())
    if args.log_level:
        config.logging.level = args.log_level.upper()

    configure_logging(config.logging)
    logger = logging.getLogger("scraper.cli")

    summary = ScraperPipeline(config, logger=logger).run(limit=args.limit)
    logger.info(
        "Run complete for %s: discovered=%s manifest=%s",
        summary.site_name,
        summary.discovered_count,
        summary.manifest_csv,
    )
    return 0
