"""
searcher.py
-----------
Fetches search results from two independent sources:
  1. DuckDuckGo  – via `duckduckgo-search` (no API key required)
  2. Brave Search – via REST API (free tier: 2,000 queries/month)

Each source returns a list of SearchResult dataclasses containing
the snippet text, title, and URL needed for name extraction.
"""

from __future__ import annotations

import os
import time
import logging
from dataclasses import dataclass, field
from typing import List, Optional

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class SearchResult:
    """A single result returned by a search engine."""
    title:   str
    snippet: str
    url:     str
    source:  str          # "duckduckgo" | "brave"


@dataclass
class SearchResponse:
    """Aggregated response from one or more search sources."""
    query:   str
    results: List[SearchResult] = field(default_factory=list)
    errors:  List[str]          = field(default_factory=list)


# ---------------------------------------------------------------------------
# Rate-limit helper
# ---------------------------------------------------------------------------

class RateLimiter:
    """Simple token-bucket rate limiter (min_interval seconds between calls)."""

    def __init__(self, min_interval: float = 1.0):
        self._min_interval = min_interval
        self._last_call:  float = 0.0

    def wait(self) -> None:
        elapsed = time.monotonic() - self._last_call
        wait_for = self._min_interval - elapsed
        if wait_for > 0:
            time.sleep(wait_for)
        self._last_call = time.monotonic()


# Shared instances (one per source so they don't block each other)
_ddg_limiter   = RateLimiter(min_interval=1.0)
_brave_limiter = RateLimiter(min_interval=1.0)


# ---------------------------------------------------------------------------
# Source 1 – DuckDuckGo (no API key)
# ---------------------------------------------------------------------------

def search_duckduckgo(
    query: str,
    max_results: int = 5,
    retries: int = 2,
) -> SearchResponse:
    """
    Search DuckDuckGo using the `duckduckgo-search` library.

    Parameters
    ----------
    query       : The search query string.
    max_results : Maximum number of results to return (default 5).
    retries     : Number of retries on transient failure.

    Returns
    -------
    SearchResponse with results populated, or errors list if failed.
    """
    response = SearchResponse(query=query)

    for attempt in range(retries + 1):
        try:
            from duckduckgo_search import DDGS

            _ddg_limiter.wait()

            with DDGS() as ddgs:
                raw = list(ddgs.text(query, max_results=max_results))

            for item in raw:
                response.results.append(SearchResult(
                    title   = item.get("title", ""),
                    snippet = item.get("body", ""),
                    url     = item.get("href", ""),
                    source  = "duckduckgo",
                ))
            return response

        except ImportError:
            response.errors.append(
                "duckduckgo-search not installed. Run: pip install duckduckgo-search"
            )
            return response

        except Exception as exc:
            logger.warning("DuckDuckGo attempt %d failed: %s", attempt + 1, exc)
            if attempt < retries:
                time.sleep(2 ** attempt)   # exponential back-off
            else:
                response.errors.append(f"DuckDuckGo error: {exc}")

    return response


# ---------------------------------------------------------------------------
# Source 2 – Brave Search REST API
# ---------------------------------------------------------------------------

BRAVE_API_URL = "https://api.search.brave.com/res/v1/web/search"


def search_brave(
    query: str,
    max_results: int = 5,
    retries: int = 2,
) -> SearchResponse:
    """
    Search using the Brave Search API.

    Requires ``BRAVE_API_KEY`` in the environment / .env file.
    Falls back gracefully with an error message if the key is missing.

    Parameters
    ----------
    query       : The search query string.
    max_results : Maximum number of results to return (default 5).
    retries     : Number of retries on transient failure.

    Returns
    -------
    SearchResponse with results populated, or errors list if failed.
    """
    response = SearchResponse(query=query)

    api_key = os.getenv("BRAVE_API_KEY", "")
    if not api_key:
        response.errors.append(
            "BRAVE_API_KEY not set in environment. "
            "Get a free key at https://brave.com/search/api/ and add it to .env"
        )
        return response

    headers = {
        "Accept":               "application/json",
        "Accept-Encoding":      "gzip",
        "X-Subscription-Token": api_key,
    }
    params = {
        "q":     query,
        "count": max_results,
    }

    for attempt in range(retries + 1):
        try:
            _brave_limiter.wait()

            resp = requests.get(
                BRAVE_API_URL,
                headers = headers,
                params  = params,
                timeout = 10,
            )
            resp.raise_for_status()
            data = resp.json()

            web_results = data.get("web", {}).get("results", [])
            for item in web_results:
                description = item.get("description", "")
                extra = item.get("extra_snippets", [])
                snippet = description + (" | " + " | ".join(extra) if extra else "")

                response.results.append(SearchResult(
                    title   = item.get("title", ""),
                    snippet = snippet,
                    url     = item.get("url", ""),
                    source  = "brave",
                ))
            return response

        except requests.HTTPError as exc:
            logger.warning("Brave HTTP error attempt %d: %s", attempt + 1, exc)
            if attempt < retries:
                time.sleep(2 ** attempt)
            else:
                response.errors.append(f"Brave HTTP error: {exc}")

        except Exception as exc:
            logger.warning("Brave attempt %d failed: %s", attempt + 1, exc)
            if attempt < retries:
                time.sleep(2 ** attempt)
            else:
                response.errors.append(f"Brave error: {exc}")

    return response


# ---------------------------------------------------------------------------
# Unified search  (calls both sources for cross-validation)
# ---------------------------------------------------------------------------

def search_all(
    queries: List[str],
    max_results_per_query: int = 5,
) -> List[SearchResult]:
    """
    Run ``queries`` against both DuckDuckGo and Brave and return a
    deduplicated, merged list of SearchResult objects.

    Strategy
    --------
    - Each query is sent to DuckDuckGo first (no key required).
    - The same queries are sent to Brave if the API key is present.
    - Duplicate URLs (same page appearing in both sources) are removed,
      keeping the first occurrence.

    Parameters
    ----------
    queries               : List of query strings (from query_builder).
    max_results_per_query : How many results to request per query.

    Returns
    -------
    Merged, deduplicated list of SearchResult objects.
    """
    all_results: List[SearchResult] = []
    seen_urls:   set[str]           = set()

    for query in queries:
        # --- DuckDuckGo ---
        ddg_resp = search_duckduckgo(query, max_results=max_results_per_query)
        if ddg_resp.errors:
            logger.warning("DDG errors for query '%s': %s", query, ddg_resp.errors)
        for r in ddg_resp.results:
            if r.url not in seen_urls:
                seen_urls.add(r.url)
                all_results.append(r)

        # --- Brave ---
        brave_resp = search_brave(query, max_results=max_results_per_query)
        if brave_resp.errors:
            logger.warning("Brave errors for query '%s': %s", query, brave_resp.errors)
        for r in brave_resp.results:
            if r.url not in seen_urls:
                seen_urls.add(r.url)
                all_results.append(r)

    return all_results
