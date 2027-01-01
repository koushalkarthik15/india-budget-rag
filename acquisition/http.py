"""Bounded, throttled HTTPS transfers with validator-backed partial resume."""

import hashlib
import re
import shutil
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests

MAX_BYTES = 200 * 1024**2

# Exact Finance Department links published at https://apfinance.gov.in/socio.html
AP_SURVEYS = (
    "https://d1iqs11s118g8j.cloudfront.net/uploads/index-docs/Socio_Economic_Survey_2021-22.pdf",
    "https://d1iqs11s118g8j.cloudfront.net/uploads/index-docs/Socio-Economic-Survey-2022-23.pdf",
    "https://d1iqs11s118g8j.cloudfront.net/uploads/index-docs/Socio_Economic_Survey_2023-24.pdf",
)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def redact(text):
    return re.sub(r"\?(?!dId=[a-z0-9]+$)[^ \r\n]+", "?[redacted]", str(text))


def check_url(url, origin=""):
    if url in AP_SURVEYS and origin in ("", url):
        return
    u = urlsplit(url)
    if re.fullmatch(
        r"https://sansad\.in/getFile/(?:lsapps/)?loksabhaquestions/annex/"
        r"\d+/AU\d+_[A-Za-z0-9]+\.pdf\?source=(?:lsapps|pqals)", url
    ):
        return
    if (
        origin
        in {
            "https://www.agriwelfare.gov.in/Documents/AR_Eng_2024_25.pdf",
            "https://agriwelfare.gov.in/Documents/AR_Eng_2024_25.pdf",
        }
        and url.partition("?")[0]
        == "https://storage.googleapis.com/moa-agriwelfare-bucket/public/Documents/AR_Eng_2024_25.pdf"
    ):
        return
    if (
        u.scheme != "https"
        or u.username is not None
        or u.port not in (443, None)
        or not u.hostname
        or not u.hostname.endswith((".gov.in", ".nic.in", ".kerala.gov.in"))
        and u.hostname != "d1jmc0u14z2tmp.cloudfront.net"
    ):
        raise ValueError(f"Unapproved origin: {u.hostname}")


def get(url, headers=None):
    origin = url
    for _ in range(5):
        check_url(url, origin)
        time.sleep(1.5)
        response = requests.get(
            url,
            headers={
                "Accept-Encoding": "identity",
                "User-Agent": "BudgetEvidence/0.1",
                **(headers or {}),
            },
            stream=True,
            timeout=(12, 45),
            allow_redirects=False,
        )
        if response.is_redirect:
            url = urljoin(url, response.headers["Location"])
            response.close()
            continue
        if response.status_code not in (200, 206, 416):
            response.close()
            response.raise_for_status()
            raise ValueError(f"Unexpected HTTP status {response.status_code}")
        return response
    raise ValueError("Too many redirects")


def retry(operation):
    for attempt in range(3):
        try:
            return operation()
        except requests.RequestException as exc:
            code = exc.response.status_code if exc.response is not None else None
            if attempt == 2 or code and code < 500 and code not in (408, 429):
                raise
            delay = exc.response.headers.get("Retry-After", "") if code else ""
            if delay and (not delay.isdigit() or int(delay) > 120):
                raise
            time.sleep(max(3 * 2**attempt, int(delay or 0)))


def index_page(url):
    with get(url) as r:
        if r.status_code != 200:
            raise ValueError("Incomplete index")
        body = bytearray()
        for block in r.iter_content(65536):
            body.extend(block)
            if len(body) > 5_000_000:
                raise ValueError("Oversized index")
        return bytes(body)


def transfer(url, part: Path, limit=MAX_BYTES):
    if shutil.disk_usage(part.parent).free < limit + 1024**3:
        raise OSError("Less than 1 GiB reserve after transfer")
    tag = part.with_suffix(".etag")
    offset = part.stat().st_size if part.exists() and tag.exists() else 0
    headers = (
        {"Range": f"bytes={offset}-", "If-Range": tag.read_text()} if offset else {}
    )
    with get(url, headers) as r:
        if r.status_code == 416:
            tag.unlink(missing_ok=True)
            raise requests.RequestException("Restart expired range")
        if r.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError("Encoded response cannot be resumed")
        etag = r.headers.get("ETag", "")
        if r.status_code == 206:
            span = re.fullmatch(
                r"bytes (\d+)-(\d+)/(\d+)", r.headers.get("Content-Range", "")
            )
            if (
                not offset
                or not span
                or int(span[1]) != offset
                or int(span[2]) + 1 != int(span[3])
                or etag != headers["If-Range"]
            ):
                tag.unlink(missing_ok=True)
                raise requests.RequestException("Untrusted range; restart")
            expected = int(span[3])
        else:
            offset = 0
            expected = int(r.headers.get("Content-Length", 0))
            tag.unlink(missing_ok=True)
        if expected > limit:
            raise ValueError(f"Above {limit // 1024**2} MiB transfer cap")
        with part.open("ab" if offset else "wb") as f:
            if not offset and re.fullmatch(r'"[^"\r\n]+"', etag):
                tag.write_text(etag)
            deadline = time.monotonic() + 600
            for block in r.iter_content(65536):
                if f.tell() + len(block) > limit or time.monotonic() > deadline:
                    raise ValueError("Transfer limit exceeded")
                f.write(block)
            if expected and f.tell() != expected:
                raise requests.RequestException("Incomplete response")
        tag.unlink(missing_ok=True)
        return redact(r.url)
