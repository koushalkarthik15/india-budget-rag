"""Typed models for scraper configuration and runtime records."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

DEFAULT_ALLOWED_EXTENSIONS = (".pdf", ".xls", ".xlsx", ".csv", ".doc", ".docx", ".zip")


@dataclass(slots=True)
class RetryPolicy:
    attempts: int = 3
    initial_backoff_seconds: float = 1.0
    backoff_multiplier: float = 2.0
    max_backoff_seconds: float = 30.0
    retry_http_statuses: tuple[int, ...] = (408, 425, 429, 500, 502, 503, 504)


@dataclass(slots=True)
class LoggingConfig:
    level: str = "INFO"
    log_file: Path = Path("data/logs/scraper.log")
    max_bytes: int = 5_000_000
    backup_count: int = 5


@dataclass(slots=True)
class SeleniumConfig:
    browser: str = "chrome"
    headless: bool = True
    implicit_wait_seconds: float = 0.0
    page_load_timeout_seconds: int = 45
    extra_arguments: list[str] = field(
        default_factory=lambda: [
            "--disable-dev-shm-usage",
            "--no-sandbox",
            "--window-size=1920,1080",
        ]
    )


@dataclass(slots=True)
class CrawlConfig:
    start_urls: list[str]
    document_link_selectors: list[str] = field(default_factory=lambda: ["a[href]"])
    mode: Literal["selenium"] = "selenium"
    allowed_extensions: tuple[str, ...] = DEFAULT_ALLOWED_EXTENSIONS
    include_keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    max_pages: int | None = 100


@dataclass(slots=True)
class DownloadConfig:
    output_dir: Path = Path("data/downloads")
    temp_dir: Path = Path("data/tmp")
    max_workers: int = 4
    chunk_size: int = 1_048_576
    overwrite: bool = False
    resume: bool = True
    verify_ssl: bool = True
    request_timeout_seconds: int = 60
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class OutputConfig:
    manifest_csv: Path = Path("manifest.csv")
    manifest_jsonl: Path | None = None
    metadata_csv: Path | None = None
    metadata_jsonl: Path | None = None


@dataclass(slots=True)
class SiteConfig:
    site_name: str
    site_code: str
    base_url: str
    crawl: CrawlConfig
    download: DownloadConfig = field(default_factory=DownloadConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    retry: RetryPolicy = field(default_factory=RetryPolicy)
    selenium: SeleniumConfig = field(default_factory=SeleniumConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)


@dataclass(slots=True)
class DiscoveredDocument:
    document_id: str
    site_name: str
    site_code: str
    url: str
    source_page: str
    title: str | None = None
    extension: str | None = None
    year: str | None = None
    document_type: str | None = None
    state: str | None = None
    source_page_title: str | None = None
    link_text: str | None = None
    discovered_at: str | None = None


@dataclass(slots=True)
class DownloadResult:
    document_id: str
    site_name: str
    site_code: str
    url: str
    resolved_url: str
    source_page: str
    source_page_title: str | None
    link_text: str | None
    status: Literal["downloaded", "skipped_exists", "failed"]
    local_path: Path | None = None
    stored_file_name: str | None = None
    content_disposition_file_name: str | None = None
    content_type: str | None = None
    content_length: int | None = None
    etag: str | None = None
    last_modified: str | None = None
    sha256: str | None = None
    discovered_at: str | None = None
    downloaded_at: str | None = None
    downloaded_bytes: int | None = None
    http_status: int | None = None
    error: str | None = None


@dataclass(slots=True)
class PipelineSummary:
    site_name: str
    discovered_count: int
    downloaded_count: int
    skipped_count: int
    failed_count: int
    manifest_csv: Path
    manifest_jsonl: Path | None
    metadata_csv: Path | None
    metadata_jsonl: Path | None
