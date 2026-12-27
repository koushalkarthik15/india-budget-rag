"""Concurrent downloader with retry, resume, and metadata capture."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
from tqdm import tqdm

from scraper.metadata import MetadataExtractor
from scraper.models import DiscoveredDocument, DownloadResult, SiteConfig
from scraper.retry import RetryableHttpError, retry
from scraper.utils import compute_sha256, ensure_directory

DEFAULT_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


class GenericDownloader:
    """Download discovered documents safely and concurrently."""

    def __init__(self, config: SiteConfig, logger: logging.Logger | None = None) -> None:
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.extractor = MetadataExtractor()
        ensure_directory(self._site_output_dir)
        ensure_directory(self._site_temp_dir)

    @property
    def _site_output_dir(self) -> Path:
        return self.config.download.output_dir / self.config.site_code

    @property
    def _site_temp_dir(self) -> Path:
        return self.config.download.temp_dir / self.config.site_code

    def _clean_folder_name(self, name: str | None, default: str) -> str:
        if not name:
            return default
        return name.replace("/", "-").replace("\\", "-").strip()

    def _build_document_dir(self, document: DiscoveredDocument) -> Path:
        state = self._clean_folder_name(document.state, "Unknown-State")
        year = self._clean_folder_name(document.year, "Unknown-Year")
        doc_type = self._clean_folder_name(document.document_type, "Unknown-Type")
        doc_dir = self._site_output_dir / state / year / doc_type
        ensure_directory(doc_dir)
        return doc_dir

    def download_documents(self, documents: list[DiscoveredDocument]) -> list[DownloadResult]:
        """Download documents concurrently and return structured results."""

        if not documents:
            return []

        results: list[DownloadResult] = []
        with ThreadPoolExecutor(max_workers=self.config.download.max_workers) as executor:
            futures = {executor.submit(self._download_document, document): document for document in documents}
            for future in tqdm(
                as_completed(futures),
                total=len(futures),
                desc="Downloading",
                unit="file",
            ):
                document = futures[future]
                try:
                    results.append(future.result())
                except Exception as exc:
                    self.logger.exception("Unhandled download failure for %s", document.url)
                    results.append(
                        self.extractor.build_result(
                            document,
                            status="failed",
                            error=str(exc),
                        )
                    )

        return sorted(results, key=lambda item: item.document_id)

    def _download_document(self, document: DiscoveredDocument) -> DownloadResult:
        existing_file = self._locate_existing_file(document)
        if existing_file is not None and not self.config.download.overwrite:
            self.logger.info("Skipping existing file for %s", document.url)
            return self.extractor.build_result(
                document,
                status="skipped_exists",
                local_path=existing_file,
                downloaded_bytes=existing_file.stat().st_size,
            )

        temp_path = self._site_temp_dir / f"{document.document_id}.part"
        return retry(
            lambda: self._download_once(document, temp_path),
            policy=self.config.retry,
            operation_name=f"download {document.url}",
            retry_exceptions=(requests.RequestException, OSError, RetryableHttpError),
            logger=self.logger,
        )

    def _download_once(self, document: DiscoveredDocument, temp_path: Path) -> DownloadResult:
        resume_from = temp_path.stat().st_size if temp_path.exists() and self.config.download.resume else 0
        request_headers = dict(self.config.download.headers)
        if resume_from > 0:
            request_headers["Range"] = f"bytes={resume_from}-"

        session = self._build_session()
        try:
            response = session.get(
                document.url,
                headers=request_headers,
                stream=True,
                allow_redirects=True,
                timeout=self.config.download.request_timeout_seconds,
                verify=self.config.download.verify_ssl,
            )

            if response.status_code == 416 and resume_from > 0:
                temp_path.unlink(missing_ok=True)
                response.close()
                return self._download_without_resume(document, temp_path)

            if response.status_code in self.config.retry.retry_http_statuses:
                response.close()
                raise RetryableHttpError(f"Retryable HTTP status: {response.status_code}")

            response.raise_for_status()

            stored_file_name = self.extractor.resolve_stored_filename(document, response)
            doc_dir = self._build_document_dir(document)
            final_path = doc_dir / stored_file_name
            if final_path.exists() and not self.config.download.overwrite:
                temp_path.unlink(missing_ok=True)
                self.logger.info("Skipping existing file for %s after resolving file name", document.url)
                return self.extractor.build_result(
                    document,
                    status="skipped_exists",
                    response=response,
                    local_path=final_path,
                    downloaded_bytes=final_path.stat().st_size,
                )

            file_mode = "ab" if resume_from > 0 and response.status_code == 206 else "wb"
            if file_mode == "wb" and temp_path.exists():
                temp_path.unlink()

            with temp_path.open(file_mode) as handle:
                for chunk in response.iter_content(chunk_size=self.config.download.chunk_size):
                    if chunk:
                        handle.write(chunk)

            temp_path.replace(final_path)
            file_size = final_path.stat().st_size
            file_hash = compute_sha256(final_path, chunk_size=self.config.download.chunk_size)
            self.logger.info("Downloaded %s to %s", document.url, final_path)
            return self.extractor.build_result(
                document,
                status="downloaded",
                response=response,
                local_path=final_path,
                sha256=file_hash,
                downloaded_bytes=file_size,
            )
        except requests.RequestException as exc:
            self.logger.warning("Request failed for %s: %s", document.url, exc)
            raise
        finally:
            session.close()

    def _download_without_resume(self, document: DiscoveredDocument, temp_path: Path) -> DownloadResult:
        self.logger.info("Restarting download without resume for %s", document.url)
        if temp_path.exists():
            temp_path.unlink()
        return self._download_once(document, temp_path)

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update({"User-Agent": DEFAULT_USER_AGENT})
        session.headers.update(self.config.download.headers)
        return session

    def _locate_existing_file(self, document: DiscoveredDocument) -> Path | None:
        doc_dir = self._build_document_dir(document)
        matches = sorted(doc_dir.glob(f"*-{document.document_id}*"))
        return matches[0] if matches else None


def main() -> None:
    import argparse
    import csv

    from scraper.config import load_site_config
    from scraper.logging_utils import configure_logging
    from scraper.metadata import RecordWriter
    from scraper.utils import stable_document_id

    parser = argparse.ArgumentParser(description="Download documents from a manifest.")
    parser.add_argument("--manifest", required=True, help="Path to manifest.csv")
    parser.add_argument("--config", required=True, help="Path to site configuration YAML")
    parser.add_argument("--log-level", default="INFO", help="Logging level")
    parser.add_argument("--output-log", default="download_log.csv", help="Path to save download_log.csv")
    args = parser.parse_args()

    config = load_site_config(args.config)
    if args.log_level:
        config.logging.level = args.log_level.upper()
    configure_logging(config.logging)

    manifest_path = Path(args.manifest)
    if not manifest_path.exists():
        logging.error("Manifest file not found: %s", manifest_path)
        return

    documents: list[DiscoveredDocument] = []
    with manifest_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            doc_url = row.get("url", "")
            if not doc_url:
                continue

            doc = DiscoveredDocument(
                document_id=stable_document_id(doc_url),
                site_name=row.get("site_name", config.site_name),
                site_code=row.get("site_code", config.site_code),
                url=doc_url,
                source_page=row.get("source_page", ""),
                title=row.get("title") or None,
                extension=row.get("extension") or None,
                year=row.get("year") or None,
                document_type=row.get("document_type") or None,
                state=row.get("state") or None,
                source_page_title=row.get("source_page_title") or None,
                link_text=row.get("link_text") or None,
                discovered_at=row.get("discovered_at") or None,
            )
            documents.append(doc)

    downloader = GenericDownloader(config)
    results = downloader.download_documents(documents)

    writer = RecordWriter()
    writer.write(results, csv_path=Path(args.output_log))
    logging.info("Wrote download results to %s", args.output_log)

if __name__ == "__main__":
    main()
