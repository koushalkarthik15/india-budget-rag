"""Small utility helpers shared across scraper modules."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
WHITESPACE_PATTERN = re.compile(r"\s+")
CONTENT_TYPE_EXTENSION_MAP = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/zip": ".zip",
    "text/csv": ".csv",
}


def utcnow_iso() -> str:
    """Return an ISO 8601 UTC timestamp with second precision."""

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def ensure_directory(path: Path) -> Path:
    """Create a directory tree if needed and return the path."""

    path.mkdir(parents=True, exist_ok=True)
    return path


def slugify(value: str, default: str = "item") -> str:
    """Convert free text into a lowercase ASCII-ish slug."""

    normalized = INVALID_FILENAME_CHARS.sub("-", value)
    normalized = WHITESPACE_PATTERN.sub("-", normalized)
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", normalized)
    normalized = normalized.strip("._-").lower()
    return normalized or default


def sanitize_filename(filename: str, default: str = "document") -> str:
    """Remove Windows-hostile filename characters."""

    cleaned = INVALID_FILENAME_CHARS.sub("_", filename)
    cleaned = WHITESPACE_PATTERN.sub("_", cleaned)
    cleaned = cleaned.strip(" ._")
    return cleaned or default


def filename_from_url(url: str) -> str | None:
    """Extract a candidate file name from a URL path."""

    path_name = Path(unquote(urlparse(url).path)).name
    return path_name or None


def stable_document_id(url: str) -> str:
    """Create a short, stable identifier for a document URL."""

    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def guess_extension_from_content_type(content_type: str | None) -> str:
    """Map common content types to file extensions."""

    if not content_type:
        return ""

    mime_type = content_type.split(";", 1)[0].strip().lower()
    return CONTENT_TYPE_EXTENSION_MAP.get(mime_type, "")


def compute_sha256(path: Path, chunk_size: int = 1_048_576) -> str:
    """Hash a file on disk without loading it into memory."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_storage_filename(
    document_id: str,
    *,
    link_text: str | None,
    url: str,
    content_disposition_name: str | None = None,
    content_type: str | None = None,
) -> str:
    """Create a human-readable, collision-resistant storage name."""

    preferred_name = content_disposition_name or filename_from_url(url) or link_text or "document"
    preferred_path = Path(preferred_name)
    suffix = preferred_path.suffix or guess_extension_from_content_type(content_type)
    stem = preferred_path.stem if preferred_path.suffix else preferred_name
    safe_stem = sanitize_filename(stem, default="document")
    truncated_stem = safe_stem[:100].rstrip("._-") or "document"
    return f"{truncated_stem}-{document_id}{suffix.lower()}"
