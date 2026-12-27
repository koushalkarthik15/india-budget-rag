"""Configuration loading and validation for scraper runs."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import yaml

from scraper.models import (
    DEFAULT_ALLOWED_EXTENSIONS,
    CrawlConfig,
    DownloadConfig,
    LoggingConfig,
    OutputConfig,
    RetryPolicy,
    SeleniumConfig,
    SiteConfig,
)
from scraper.utils import slugify


class ConfigurationError(ValueError):
    """Raised when a site configuration is invalid."""


def load_site_config(config_path: str | Path, runtime_base_dir: str | Path | None = None) -> SiteConfig:
    """Load a YAML site configuration and resolve relative paths."""

    path = Path(config_path).expanduser().resolve()
    if not path.exists():
        raise ConfigurationError(f"Configuration file not found: {path}")

    base_dir = Path(runtime_base_dir).resolve() if runtime_base_dir else Path.cwd().resolve()
    raw_data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw_data, dict):
        raise ConfigurationError("Configuration root must be a mapping.")

    crawl_raw = _as_mapping(raw_data.get("crawl"), "crawl")
    starts = _as_string_list(crawl_raw.get("start_urls", []))
    base_url = str(raw_data.get("base_url") or (starts[0] if starts else "")).strip()
    if any(urlparse(u).scheme not in ("http","https") or not urlparse(u).hostname for u in [base_url,*starts]):
        raise ConfigurationError("A valid HTTP(S) base_url or start URL is required.")

    site_name = str(raw_data.get("site_name") or _derive_site_name(base_url))
    site_code = str(raw_data.get("site_code") or slugify(site_name))

    start_urls = starts or [base_url]
    crawl = CrawlConfig(
        start_urls=start_urls,
        document_link_selectors=_as_string_list(crawl_raw.get("document_link_selectors",["a[href]"])),
        mode="selenium",
        allowed_extensions=tuple(
            _normalise_extensions(raw_data.get("allowed_extensions", crawl_raw.get("allowed_extensions")))
        ),
        include_keywords=_as_string_list(raw_data.get("include_keywords", crawl_raw.get("include_keywords", []))),
        exclude_keywords=_as_string_list(raw_data.get("exclude_keywords", crawl_raw.get("exclude_keywords", []))),
        max_pages=_optional_int(crawl_raw.get("max_pages", raw_data.get("max_pages", 100))),
    )

    output_raw = _as_mapping(raw_data.get("output"), "output")
    output = OutputConfig(
        manifest_csv=_resolve_path(output_raw.get("manifest_csv", "manifest.csv"), base_dir),
        manifest_jsonl=_resolve_optional_path(output_raw.get("manifest_jsonl"), base_dir),
        metadata_csv=_resolve_optional_path(output_raw.get("metadata_csv"), base_dir),
        metadata_jsonl=_resolve_optional_path(output_raw.get("metadata_jsonl"), base_dir),
    )

    retry_raw = _as_mapping(raw_data.get("retry"), "retry")
    retry = RetryPolicy(
        attempts=max(1, int(retry_raw.get("attempts", 3))),
        initial_backoff_seconds=float(retry_raw.get("initial_backoff_seconds", 1.0)),
        backoff_multiplier=float(retry_raw.get("backoff_multiplier", 2.0)),
        max_backoff_seconds=float(retry_raw.get("max_backoff_seconds", 30.0)),
        retry_http_statuses=tuple(
            int(code) for code in retry_raw.get("retry_http_statuses", RetryPolicy().retry_http_statuses)
        ),
    )

    selenium_raw = _as_mapping(raw_data.get("selenium"), "selenium")
    selenium = SeleniumConfig(
        browser=str(selenium_raw.get("browser", "chrome")).lower(),
        headless=bool(selenium_raw.get("headless", True)),
        implicit_wait_seconds=float(selenium_raw.get("implicit_wait_seconds", 0.0)),
        page_load_timeout_seconds=int(selenium_raw.get("page_load_timeout_seconds", 45)),
        extra_arguments=_as_string_list(selenium_raw.get("extra_arguments", SeleniumConfig().extra_arguments)),
    )

    logging_raw = _as_mapping(raw_data.get("logging"), "logging")
    logging_config = LoggingConfig(
        level=str(logging_raw.get("level", "INFO")).upper(),
        log_file=_resolve_path(logging_raw.get("log_file", "data/logs/scraper.log"), base_dir),
        max_bytes=max(1, int(logging_raw.get("max_bytes", 5_000_000))),
        backup_count=max(1, int(logging_raw.get("backup_count", 5))),
    )

    return SiteConfig(
        site_name=site_name,
        site_code=site_code,
        base_url=base_url,
        crawl=crawl,
        download=DownloadConfig(output_dir=_resolve_path(_as_mapping(raw_data.get("download"),"download").get("output_dir","data/downloads"),base_dir)),
        output=output,
        retry=retry,
        selenium=selenium,
        logging=logging_config,
    )


def _as_mapping(value: object, field_name: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigurationError(f"The '{field_name}' section must be a mapping.")
    return value


def _as_string_list(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigurationError("Expected a list of strings.")
    return [str(item).strip() for item in value if str(item).strip()]


def _normalise_extensions(value: object) -> list[str]:
    extensions = _as_string_list(value if value is not None else [])
    if not extensions:
        return list(DEFAULT_ALLOWED_EXTENSIONS)
    normalized: list[str] = []
    for extension in extensions:
        cleaned = extension.lower()
        if not cleaned.startswith("."):
            cleaned = f".{cleaned}"
        normalized.append(cleaned)
    return normalized


def _optional_int(value: object) -> int | None:
    if value in (None, ""):
        return None
    return max(1, int(value))


def _resolve_path(value: str | Path, base_dir: Path) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


def _resolve_optional_path(value: str | Path | None, base_dir: Path) -> Path | None:
    if value in (None, ""):
        return None
    return _resolve_path(value, base_dir)


def _derive_site_name(base_url: str) -> str:
    host = urlparse(base_url).netloc or base_url
    return host.removeprefix("www.")
