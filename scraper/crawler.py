"""Generic Selenium crawler for document discovery."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup, Tag
from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By

from scraper.inference import (
    derive_title,
    infer_document_type,
    infer_extension,
    infer_state,
    infer_year,
    matches_keyword_rules,
)
from scraper.models import DiscoveredDocument, SiteConfig
from scraper.retry import retry
from scraper.utils import stable_document_id, utcnow_iso


@dataclass(slots=True)
class FetchedPage:
    url: str
    html: str
    title: str | None = None


class SeleniumPageFetcher:
    """HTML fetcher backed by Selenium and webdriver-manager."""

    def __init__(self, config: SiteConfig) -> None:
        self.config = config
        self.driver = self._build_driver()

    def _build_driver(self) -> webdriver.Chrome:
        if self.config.selenium.browser != "chrome":
            raise ValueError("Only Chrome is supported by the generic Selenium crawler.")

        options = ChromeOptions()
        if self.config.selenium.headless:
            options.add_argument("--headless=new")
        options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-gpu")
        options.add_argument("--disable-dev-shm-usage")
        options.page_load_strategy = 'eager'

        for argument in self.config.selenium.extra_arguments:
            options.add_argument(argument)

        # Selenium 4.6+ automatically manages drivers (Selenium Manager).
        # We no longer need webdriver-manager, which was causing the v114 downgrade bug.
        driver = webdriver.Chrome(options=options)
        driver.execute_cdp_cmd("Browser.setDownloadBehavior", {"behavior": "deny"})
        driver.implicitly_wait(self.config.selenium.implicit_wait_seconds)
        driver.set_page_load_timeout(self.config.selenium.page_load_timeout_seconds)
        return driver

    def fetch(self, url: str) -> FetchedPage:
        self.driver.get(url)
        # Explicitly wait for links to render (fixes JS-heavy sites like Union Budget)
        try:
            WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.TAG_NAME, "a"))
            )
        except Exception:
            pass # Fallback to grabbing whatever source is available if timeout occurs

        return FetchedPage(url=self.driver.current_url, html=self.driver.page_source, title=self.driver.title)

    def close(self) -> None:
        self.driver.quit()


class GenericCrawler:
    """Traverse a site with Selenium and discover downloadable documents."""

    def __init__(self, config: SiteConfig, logger: logging.Logger | None = None) -> None:
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.base_netloc = urlparse(config.base_url).netloc.lower()

    def discover_documents(self) -> list[DiscoveredDocument]:
        """Walk site pages and return unique downloadable document candidates."""

        fetcher = SeleniumPageFetcher(self.config)
        page_queue = deque(self._canonicalize_url(url) for url in self.config.crawl.start_urls)
        visited_pages: set[str] = set()
        discovered_by_url: dict[str, DiscoveredDocument] = {}

        try:
            while page_queue:
                if self.config.crawl.max_pages is not None and len(visited_pages) >= self.config.crawl.max_pages:
                    break

                page_url = page_queue.popleft()
                if not page_url or page_url in visited_pages:
                    continue

                page = retry(
                    lambda: fetcher.fetch(page_url),
                    policy=self.config.retry,
                    operation_name=f"fetch page {page_url}",
                    retry_exceptions=(RuntimeError, WebDriverException),
                    logger=self.logger,
                )
                page_url = self._canonicalize_url(page.url)
                visited_pages.add(page_url)

                documents = self.extract_documents_from_html(
                    page.html,
                    source_url=page_url,
                    source_page_title=page.title,
                )
                for document in documents:
                    discovered_by_url.setdefault(document.url, document)

                for next_url in self.extract_internal_page_urls(page.html, source_url=page_url):
                    if next_url not in visited_pages:
                        page_queue.append(next_url)

                self.logger.info(
                    "Scanned %s and found %s candidate documents so far.",
                    page_url,
                    len(discovered_by_url),
                )
        finally:
            fetcher.close()

        return list(discovered_by_url.values())

    def extract_documents_from_html(
        self,
        html: str,
        *,
        source_url: str,
        source_page_title: str | None = None,
    ) -> list[DiscoveredDocument]:
        """Extract document links and infer metadata from an HTML page."""

        soup = BeautifulSoup(html, "html.parser")
        page_title = source_page_title or self._page_title(soup)
        discovered: list[DiscoveredDocument] = []
        seen_urls: set[str] = set()

        for anchor in soup.select(", ".join(self.config.crawl.document_link_selectors or ["a[href]"])):
            if not isinstance(anchor, Tag):
                continue

            absolute_url = self._canonicalize_url(urljoin(source_url, anchor.get("href", "").strip()))
            if not absolute_url or absolute_url in seen_urls:
                continue
            if not self._is_downloadable_document_url(absolute_url):
                continue

            link_text = anchor.get_text(" ", strip=True) or None
            title = derive_title(link_text=link_text, url=absolute_url, page_title=page_title)
            if not matches_keyword_rules(
                url=absolute_url,
                title=title,
                page_title=page_title,
                include_keywords=self.config.crawl.include_keywords,
                exclude_keywords=self.config.crawl.exclude_keywords,
            ):
                continue

            seen_urls.add(absolute_url)
            discovered.append(
                DiscoveredDocument(
                    document_id=stable_document_id(absolute_url),
                    site_name=self.config.site_name,
                    site_code=self.config.site_code,
                    url=absolute_url,
                    source_page=source_url,
                    title=title,
                    extension=infer_extension(absolute_url),
                    year=infer_year(title, absolute_url, page_title, link_text),
                    document_type=infer_document_type(title, absolute_url, page_title, link_text),
                    state=infer_state(title, absolute_url, page_title, link_text),
                    source_page_title=page_title,
                    link_text=link_text,
                    discovered_at=utcnow_iso(),
                )
            )

        return discovered

    def extract_internal_page_urls(self, html: str, *, source_url: str) -> list[str]:
        """Extract crawlable on-site page links from an HTML page."""

        soup = BeautifulSoup(html, "html.parser")
        urls: list[str] = []
        seen_urls: set[str] = set()

        for anchor in soup.find_all("a", href=True):
            if not isinstance(anchor, Tag):
                continue

            absolute_url = self._canonicalize_url(urljoin(source_url, anchor.get("href", "").strip()))
            if not absolute_url or absolute_url in seen_urls:
                continue
            if anchor.has_attr("download") or infer_extension(absolute_url) not in {
                "", ".htm", ".html", ".php", ".asp", ".aspx", ".jsp", ".do"
            } or self._is_downloadable_document_url(absolute_url):
                continue
            if not self._is_same_site_url(absolute_url):
                continue

            seen_urls.add(absolute_url)
            urls.append(absolute_url)

        return urls

    def _is_downloadable_document_url(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return False
        return infer_extension(url) in self.config.crawl.allowed_extensions

    def _is_same_site_url(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return False
        host = parsed.netloc.lower()
        return host == self.base_netloc or host.endswith(f".{self.base_netloc}")

    def _canonicalize_url(self, url: str) -> str:
        if not url:
            return ""
        clean_url, _ = urldefrag(url)
        parsed = urlparse(clean_url)
        if parsed.scheme in {"mailto", "javascript", "tel"}:
            return ""
        if parsed.scheme and parsed.scheme not in {"http", "https"}:
            return ""
        return clean_url

    def _page_title(self, soup: BeautifulSoup) -> str | None:
        if soup.title and soup.title.string:
            return soup.title.string.strip()
        return None
