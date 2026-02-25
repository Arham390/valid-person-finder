"""
searcher.py
-----------
Fetches search results from multiple sources:
  1. DuckDuckGo (duckduckgo-search library)  — no API key required
  2. DuckDuckGo HTML lite   — BeautifulSoup fallback if library returns nothing
  3. Brave Search REST API  — free tier, 2,000 queries/month (optional)

Returns SearchResult dataclasses for use by extractor.py.
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import List

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class SearchResult:
    title:   str
    snippet: str
    url:     str
    source:  str    # "duckduckgo" | "brave"


@dataclass
class SearchResponse:
    query:   str
    results: List[SearchResult] = field(default_factory=list)
    errors:  List[str]          = field(default_factory=list)


# ---------------------------------------------------------------------------
# Rate limiter
# ---------------------------------------------------------------------------

class RateLimiter:
    def __init__(self, min_interval: float = 1.0):
        self._min_interval = min_interval
        self._last: float  = 0.0

    def wait(self) -> None:
        elapsed = time.monotonic() - self._last
        remaining = self._min_interval - elapsed
        if remaining > 0:
            time.sleep(remaining)
        self._last = time.monotonic()


_ddg_limiter   = RateLimiter(1.0)
_brave_limiter = RateLimiter(1.0)


# ---------------------------------------------------------------------------
# Source 1a – DuckDuckGo via library
# ---------------------------------------------------------------------------

def _search_ddg_library(query: str, max_results: int = 5) -> List[SearchResult]:
    """Use duckduckgo-search library (fastest path, no key)."""
    try:
        from duckduckgo_search import DDGS
        _ddg_limiter.wait()
        with DDGS() as ddgs:
            raw = list(ddgs.text(query, max_results=max_results))
        return [
            SearchResult(
                title   = r.get("title", ""),
                snippet = r.get("body", ""),
                url     = r.get("href", ""),
                source  = "duckduckgo",
            )
            for r in raw
        ]
    except ImportError:
        logger.warning("duckduckgo-search not installed")
        return []
    except Exception as exc:
        logger.warning("DDG library error: %s", exc)
        return []


# ---------------------------------------------------------------------------
# Source 1b – DuckDuckGo HTML lite (fallback)
# ---------------------------------------------------------------------------

_DDG_HTML_URL = "https://html.duckduckgo.com/html/"
_DDG_HEADERS  = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml",
    "Referer": "https://duckduckgo.com/",
}


def _search_ddg_html(query: str, max_results: int = 5) -> List[SearchResult]:
    """
    Scrape DuckDuckGo's HTML-only endpoint.
    Reliable fallback when the library returns nothing.
    """
    try:
        _ddg_limiter.wait()
        resp = requests.post(
            _DDG_HTML_URL,
            data    = {"q": query, "b": "", "kl": ""},
            headers = _DDG_HEADERS,
            timeout = 10,
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        results: List[SearchResult] = []
        for result_div in soup.select("div.result")[:max_results]:
            # Title and URL
            a_tag = result_div.select_one("a.result__a")
            title = a_tag.get_text(strip=True) if a_tag else ""
            href  = a_tag["href"] if a_tag and a_tag.get("href") else ""

            # Resolve DDG redirect URLs (//duckduckgo.com/l/?uddg=...)
            if "duckduckgo.com/l/" in href:
                m = re.search(r"uddg=([^&]+)", href)
                if m:
                    from urllib.parse import unquote
                    href = unquote(m.group(1))

            # Snippet
            snippet_tag = result_div.select_one("a.result__snippet")
            snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""

            if title or snippet:
                results.append(SearchResult(
                    title   = title,
                    snippet = snippet,
                    url     = href,
                    source  = "duckduckgo",
                ))

        logger.info("DDG HTML returned %d results for %r", len(results), query)
        return results

    except Exception as exc:
        logger.warning("DDG HTML fallback error: %s", exc)
        return []


# ---------------------------------------------------------------------------
# Source 1 – DuckDuckGo (library → HTML fallback)
# ---------------------------------------------------------------------------

def search_duckduckgo(
    query: str,
    max_results: int = 5,
    retries: int = 1,
) -> SearchResponse:
    """
    Search DuckDuckGo. Tries the library first; falls back to the
    HTML endpoint if the library returns no results.
    """
    response = SearchResponse(query=query)

    for attempt in range(retries + 1):
        # 1a. Library
        results = _search_ddg_library(query, max_results)

        # 1b. HTML fallback
        if not results:
            logger.info("DDG library empty — trying HTML fallback")
            results = _search_ddg_html(query, max_results)

        if results:
            response.results = results
            return response

        if attempt < retries:
            time.sleep(2)

    response.errors.append(f"DuckDuckGo returned no results for: {query!r}")
    return response


# ---------------------------------------------------------------------------
# Source 2 – Brave Search REST API
# ---------------------------------------------------------------------------

BRAVE_API_URL = "https://api.search.brave.com/res/v1/web/search"


def search_brave(
    query: str,
    max_results: int = 5,
    retries: int = 1,
) -> SearchResponse:
    """Brave Search API (requires BRAVE_API_KEY in .env)."""
    response = SearchResponse(query=query)

    api_key = os.getenv("BRAVE_API_KEY", "")
    if not api_key:
        response.errors.append(
            "BRAVE_API_KEY not set — skipping Brave Search. "
            "Get a free key at https://brave.com/search/api/"
        )
        return response

    headers = {
        "Accept":               "application/json",
        "Accept-Encoding":      "gzip",
        "X-Subscription-Token": api_key,
    }

    for attempt in range(retries + 1):
        try:
            _brave_limiter.wait()
            resp = requests.get(
                BRAVE_API_URL,
                headers = headers,
                params  = {"q": query, "count": max_results},
                timeout = 10,
            )
            resp.raise_for_status()
            data = resp.json()

            for item in data.get("web", {}).get("results", []):
                desc  = item.get("description", "")
                extra = item.get("extra_snippets", [])
                snippet = desc + (" | " + " | ".join(extra) if extra else "")
                response.results.append(SearchResult(
                    title   = item.get("title", ""),
                    snippet = snippet,
                    url     = item.get("url", ""),
                    source  = "brave",
                ))
            return response

        except Exception as exc:
            logger.warning("Brave attempt %d failed: %s", attempt + 1, exc)
            if attempt < retries:
                time.sleep(2 ** attempt)
            else:
                response.errors.append(f"Brave error: {exc}")

    return response


# ---------------------------------------------------------------------------
# Unified search
# ---------------------------------------------------------------------------

def search_all(
    queries: List[str],
    max_results_per_query: int = 5,
) -> List[SearchResult]:
    """
    Run all queries against DuckDuckGo and Brave, deduplicate by URL,
    and return a merged list of SearchResult objects.
    """
    all_results: List[SearchResult] = []
    seen_urls:   set[str]           = set()

    for query in queries:
        for resp in [
            search_duckduckgo(query, max_results=max_results_per_query),
            search_brave(query, max_results=max_results_per_query),
        ]:
            if resp.errors:
                logger.debug("Search errors for %r: %s", query, resp.errors)
            for r in resp.results:
                if r.url and r.url not in seen_urls:
                    seen_urls.add(r.url)
                    all_results.append(r)

    return all_results
