"""Metadata extraction and persistence utilities."""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import unquote

import pandas as pd

from scraper.models import DiscoveredDocument, DownloadResult
from scraper.utils import build_storage_filename, ensure_directory, utcnow_iso


class MetadataExtractor:
    """Derive structured metadata from HTTP responses and local files."""

    def parse_content_disposition_filename(self, header_value: str | None) -> str | None:
        """Extract a filename from a Content-Disposition header when present."""

        if not header_value:
            return None

        parts = [part.strip() for part in header_value.split(";")]
        for part in parts:
            lower_part = part.lower()
            if lower_part.startswith("filename*="):
                encoded = part.split("=", 1)[1].strip().strip('"')
                if "''" in encoded:
                    encoded = encoded.split("''", 1)[1]
                return unquote(encoded)
            if lower_part.startswith("filename="):
                return unquote(part.split("=", 1)[1].strip().strip('"'))
        return None

    def resolve_stored_filename(self, document: DiscoveredDocument, response: Any) -> str:
        """Build a deterministic storage name for a document."""

        content_disposition_name = self.parse_content_disposition_filename(
            response.headers.get("Content-Disposition")
        )
        content_type = response.headers.get("Content-Type")
        return build_storage_filename(
            document.document_id,
            link_text=document.link_text,
            url=document.url,
            content_disposition_name=content_disposition_name,
            content_type=content_type,
        )

    def build_result(
        self,
        document: DiscoveredDocument,
        *,
        status: str,
        response: Any | None = None,
        local_path: Path | None = None,
        sha256: str | None = None,
        downloaded_bytes: int | None = None,
        error: str | None = None,
    ) -> DownloadResult:
        """Convert a crawl document and optional HTTP response into a download record."""

        headers = response.headers if response is not None else {}
        content_disposition_name = self.parse_content_disposition_filename(
            headers.get("Content-Disposition")
        )
        stored_file_name = local_path.name if local_path else None

        if downloaded_bytes is None and local_path and local_path.exists():
            downloaded_bytes = local_path.stat().st_size

        content_length = _coerce_int(headers.get("Content-Length"))
        if downloaded_bytes is not None:
            content_length = downloaded_bytes

        return DownloadResult(
            document_id=document.document_id,
            site_name=document.site_name,
            site_code=document.site_code,
            url=document.url,
            resolved_url=getattr(response, "url", document.url) if response is not None else document.url,
            source_page=document.source_page,
            source_page_title=document.source_page_title,
            link_text=document.link_text,
            status=status,
            local_path=local_path,
            stored_file_name=stored_file_name,
            content_disposition_file_name=content_disposition_name,
            content_type=headers.get("Content-Type"),
            content_length=content_length,
            etag=headers.get("ETag"),
            last_modified=headers.get("Last-Modified"),
            sha256=sha256,
            discovered_at=document.discovered_at,
            downloaded_at=utcnow_iso(),
            downloaded_bytes=downloaded_bytes,
            http_status=getattr(response, "status_code", None) if response is not None else None,
            error=error,
        )


class RecordWriter:
    """Persist tabular records as CSV and JSONL."""

    def write(
        self,
        records: Sequence[Mapping[str, Any] | Any],
        *,
        csv_path: Path,
        jsonl_path: Path | None = None,
    ) -> None:
        """Write a record set to CSV and JSONL files."""

        json_ready_records = [self._record_to_json(record) for record in records]
        csv_ready_records = [self._record_to_csv_row(record) for record in json_ready_records]

        ensure_directory(csv_path.parent)
        dataframe = pd.DataFrame(csv_ready_records)
        dataframe.to_csv(csv_path, index=False)

        if jsonl_path is not None:
            ensure_directory(jsonl_path.parent)
            with jsonl_path.open("w", encoding="utf-8") as handle:
                for record in json_ready_records:
                    handle.write(json.dumps(record, ensure_ascii=True) + "\n")

    def _record_to_json(self, record: Mapping[str, Any] | Any) -> dict[str, Any]:
        if is_dataclass(record):
            payload = asdict(record)
        elif isinstance(record, Mapping):
            payload = dict(record)
        else:
            raise TypeError("Records must be dataclasses or mappings.")

        return {key: self._json_value(value) for key, value in payload.items()}

    def _record_to_csv_row(self, record: Mapping[str, Any]) -> dict[str, Any]:
        return {key: self._csv_value(value) for key, value in record.items()}

    def _json_value(self, value: Any) -> Any:
        if isinstance(value, Path):
            return str(value)
        if isinstance(value, dict):
            return {key: self._json_value(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._json_value(item) for item in value]
        if isinstance(value, tuple):
            return [self._json_value(item) for item in value]
        return value

    def _csv_value(self, value: Any) -> Any:
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=True, sort_keys=True)
        return value


def _coerce_int(value: object) -> int | None:
    if value in (None, ""):
        return None
    return int(value)
