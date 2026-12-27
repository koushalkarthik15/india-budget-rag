"""Generic metadata inference helpers for discovered documents."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urlparse

DOCUMENT_TYPE_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("budget_speech", ("budget speech",)),
    ("budget_at_glance", ("budget at a glance",)),
    ("annual_financial_statement", ("annual financial statement", "afs")),
    ("detailed_demands", ("detailed demands for grants", "detailed demand for grants", "detailed demands")),
    ("demands_for_grants", ("demand for grants", "demands for grants")),
    ("expenditure_profile", ("expenditure profile",)),
    ("receipts_budget", ("receipt budget", "receipts budget")),
    ("finance_bill", ("finance bill",)),
    ("finance_accounts", ("finance accounts",)),
    ("appropriation_accounts", ("appropriation accounts",)),
    ("outcome_budget", ("outcome budget",)),
    ("budget_estimates", ("budget estimates", "budget estimate")),
)

INDIAN_STATES: tuple[str, ...] = (
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
)

YEAR_PATTERN = re.compile(r"\b((?:19|20)\d{2})(?:\s*[-/]\s*(?:\d{2}|\d{4}))?\b")


def infer_extension(url: str) -> str:
    """Return a normalized extension from a document URL."""
    return Path(urlparse(url).path).suffix.lower()


def derive_title(*, link_text: str | None, url: str, page_title: str | None) -> str:
    """Build a best-effort human-readable title for a document."""
    if link_text and link_text.strip():
        return _normalize_whitespace(link_text)

    file_name = Path(unquote(urlparse(url).path)).stem
    if file_name:
        return _normalize_whitespace(re.sub(r"[_-]+", " ", file_name))

    if page_title and page_title.strip():
        return _normalize_whitespace(page_title)

    return "Untitled document"


def infer_year(*values: str | None) -> str | None:
    """Extract a year-like token from free text."""
    combined = " ".join(value for value in values if value)
    match = YEAR_PATTERN.search(combined)
    return match.group(1) if match else None


def infer_document_type(*values: str | None) -> str | None:
    """Infer a coarse document category from text."""
    combined = " ".join(value for value in values if value).lower()
    for document_type, keywords in DOCUMENT_TYPE_PATTERNS:
        if any(keyword in combined for keyword in keywords):
            return document_type
    return None


def infer_state(*values: str | None) -> str | None:
    """Infer an Indian state or union territory from text."""
    combined = " ".join(value for value in values if value).lower()
    for state in sorted(INDIAN_STATES, key=len, reverse=True):
        pattern = r"\b" + re.escape(state.lower()).replace(r"\ ", r"[\s_-]+") + r"\b"
        if re.search(pattern, combined):
            return state
    return None


def matches_keyword_rules(
    *,
    url: str,
    title: str | None,
    page_title: str | None,
    include_keywords: list[str],
    exclude_keywords: list[str],
) -> bool:
    """Apply include and exclude keyword filters to a candidate document."""
    haystack = " ".join(part for part in (url, title, page_title) if part).lower()
    if any(keyword.lower() in haystack for keyword in exclude_keywords):
        return False
    if not include_keywords:
        return True
    return any(keyword.lower() in haystack for keyword in include_keywords)


def _normalize_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
