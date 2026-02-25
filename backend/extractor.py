"""
extractor.py
------------
Extracts a person's first and last name from search snippets and,
where possible, from live web pages (via BeautifulSoup).

Extraction pipeline:
  1. Regex  – 5 patterns tuned to real DDG/Brave snippet formats
  2. spaCy  – NER PERSON entity extraction
  3. BeautifulSoup – live page fetch for JSON-LD, <title>, headings
     (LinkedIn skipped; snippet data still used)
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import List
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from backend.models import NameCandidate, SearchEngine, SourceType
from backend.searcher import SearchResult

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Words that disqualify a token as part of a person name
# ---------------------------------------------------------------------------

_STOP_WORDS = {
    "ceo", "cfo", "cto", "cmo", "coo", "founder", "director", "manager",
    "president", "officer", "head", "chief", "executive", "vice", "senior",
    "global", "regional", "general", "managing", "board", "partner",
    "linkedin", "twitter", "facebook", "instagram", "youtube", "wikipedia",
    "the", "and", "for", "inc", "llc", "ltd", "meta", "google", "apple",
    "from", "with", "about", "who", "has", "his", "her", "its", "this",
}


def _is_valid_name(first: str, last: str) -> bool:
    """Return True only if both tokens look like real name parts."""
    for part in (first, last):
        if len(part) < 2:
            return False
        if part.lower() in _STOP_WORDS:
            return False
        if any(ch.isdigit() for ch in part):
            return False
    return True


# ---------------------------------------------------------------------------
# Regex patterns (priority order — most specific first)
# ---------------------------------------------------------------------------

# P1: "FirstName [Middle] LastName – Site"  (Wikipedia / company exec page title)
#     e.g. "Mark Zuckerberg - Wikipedia"
#          "Mark Elliot Zuckerberg – Wikipedia"
_P1 = re.compile(
    r"([A-Z][a-z]{1,20})(?:\s+[A-Z][a-z]{1,15})?\s+([A-Z][a-z]{1,20})\s*[-\u2013|]"
)

# P2: "FirstName LastName is/was/serves ..."
#     e.g. "Mark Zuckerberg is the founder, chairman and CEO"
_P2 = re.compile(
    r"([A-Z][a-z]{1,20})\s+([A-Z][a-z]{1,20})\s+"
    r"(?:is|was|serves|joined|became|has been)\b"
)

# P3: "<Role>: FirstName LastName"  or  "<Role> FirstName LastName"
#     e.g. "CEO: John Smith"  "Chairman and CEO Mark Zuckerberg"
_P3 = re.compile(
    r"(?:CEO|CFO|CTO|CMO|COO|Founder|Director|Manager|President|Officer|Chairman)"
    r"(?:\s+(?:and|&|,)\s+\w+)?"
    r"[\s:,]+([A-Z][a-z]{1,20})\s+([A-Z][a-z]{1,20})"
)

# P4: "FirstName LastName, <Title-keyword>"
#     e.g. "John Smith, Chief Executive Officer"
_P4 = re.compile(
    r"([A-Z][a-z]{1,20})\s+([A-Z][a-z]{1,20})"
    r",\s+(?:Chief|Senior|Head|Director|Founder|President|Managing|Co-Founder|Vice)"
)

# P5: broad fallback — any two consecutive 3+ char Title-case words
_P5 = re.compile(r"([A-Z][a-z]{2,20})\s+([A-Z][a-z]{2,20})")

_ALL_PATTERNS = [_P1, _P2, _P3, _P4, _P5]


def _extract_regex(text: str) -> List[tuple[str, str]]:
    """Run all patterns; return deduplicated valid (first, last) pairs."""
    seen: set[str] = set()
    results: List[tuple[str, str]] = []
    for pattern in _ALL_PATTERNS:
        for m in pattern.finditer(text):
            first, last = m.group(1), m.group(2)
            key = f"{first.lower()}|{last.lower()}"
            if _is_valid_name(first, last) and key not in seen:
                seen.add(key)
                results.append((first, last))
    return results


# ---------------------------------------------------------------------------
# spaCy NER (Step 2)
# ---------------------------------------------------------------------------

_nlp = None  # lazy-loaded once


def _get_nlp():
    global _nlp
    if _nlp is None:
        try:
            import spacy
            _nlp = spacy.load("en_core_web_sm")
        except (ImportError, OSError):
            logger.warning("spaCy 'en_core_web_sm' not available — skipping NER step")
            _nlp = False
    return _nlp


def _extract_spacy(text: str) -> List[tuple[str, str]]:
    nlp = _get_nlp()
    if not nlp:
        return []
    doc = nlp(text)
    results: List[tuple[str, str]] = []
    for ent in doc.ents:
        if ent.label_ == "PERSON":
            parts = ent.text.split()
            if len(parts) >= 2:
                first, last = parts[0], parts[-1]
                if _is_valid_name(first, last):
                    results.append((first, last))
    return results


# ---------------------------------------------------------------------------
# BeautifulSoup live fetch (Step 3)
# ---------------------------------------------------------------------------

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_SKIP_DOMAINS = {"linkedin.com", "www.linkedin.com"}


def _classify_source(url: str) -> SourceType:
    domain = urlparse(url).netloc.lower()
    if "linkedin" in domain:
        return SourceType.LINKEDIN
    if "wikipedia" in domain:
        return SourceType.WIKIPEDIA
    if "crunchbase" in domain:
        return SourceType.CRUNCHBASE
    if any(x in domain for x in [
        "techcrunch", "forbes", "reuters", "bloomberg",
        "businesswire", "prnewswire", "wsj", "ft.com",
    ]):
        return SourceType.NEWS
    return SourceType.COMPANY


def _fetch_page_candidates(url: str, timeout: tuple = (3, 5)) -> List[tuple[str, str]]:
    """
    Fetch a URL and extract names from JSON-LD, <title>, meta description,
    and heading tags. Returns deduplicated (first, last) pairs.
    Uses a (connect_timeout, read_timeout) tuple to avoid hanging workers.
    """
    domain = urlparse(url).netloc.lower()
    if any(skip in domain for skip in _SKIP_DOMAINS):
        return []

    try:
        resp = requests.get(url, headers=_HEADERS, timeout=timeout)
        resp.raise_for_status()
    except Exception as exc:
        logger.debug("Could not fetch %s: %s", url, exc)
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    candidates: List[tuple[str, str]] = []

    # JSON-LD structured data
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
            items = data if isinstance(data, list) else [data]
            for item in items:
                raw_name = item.get("name") or ""
                if not raw_name and isinstance(item.get("founder"), dict):
                    raw_name = item["founder"].get("name", "")
                if raw_name:
                    parts = raw_name.strip().split()
                    if len(parts) >= 2:
                        first, last = parts[0], parts[-1]
                        if _is_valid_name(first, last):
                            candidates.append((first, last))
        except (json.JSONDecodeError, AttributeError):
            pass

    # <title> tag
    title_text = soup.title.string if soup.title else ""
    candidates += _extract_regex(title_text or "")
    candidates += _extract_spacy(title_text or "")

    # <meta name="description">
    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        candidates += _extract_regex(meta["content"])
        candidates += _extract_spacy(meta["content"])

    # h1 / h2 headings
    for tag in soup.find_all(["h1", "h2"])[:10]:
        heading = tag.get_text(" ", strip=True)
        candidates += _extract_regex(heading)
        candidates += _extract_spacy(heading)

    return candidates


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_candidates(
    results: List[SearchResult],
    designation: str,
    fetch_pages: bool = True,
) -> List[NameCandidate]:
    """
    Extract NameCandidate objects from a list of SearchResult objects.

    Steps
    -----
    1. Regex + spaCy on title+snippet for every result (fast, no network)
    2. BeautifulSoup deep fetch on top-5 non-LinkedIn URLs (optional)

    Returns deduplicated candidates ordered by first-seen priority.
    """
    candidates: List[NameCandidate] = []
    seen: set[str] = set()

    def _add(first: str, last: str, result: SearchResult) -> None:
        key = f"{first.lower()}|{last.lower()}"
        if key not in seen:
            seen.add(key)
            candidates.append(NameCandidate(
                first_name  = first,
                last_name   = last,
                raw_text    = result.snippet[:300],
                source_url  = result.url,
                source_type = _classify_source(result.url),
                engine      = SearchEngine(result.source),
            ))

    # Step 1 — snippet extraction
    for result in results:
        text = f"{result.title} {result.snippet}"
        for first, last in _extract_regex(text):
            _add(first, last, result)
        for first, last in _extract_spacy(text):
            _add(first, last, result)

    # Step 2 — BeautifulSoup live page fetch
    if fetch_pages:
        unique_results = list({r.url: r for r in results}.values())[:3]  # cap at 3
        for result in unique_results:
            time.sleep(0.5)
            for first, last in _fetch_page_candidates(result.url):
                _add(first, last, result)

    return candidates
