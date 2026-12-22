"""Free DuckDuckGo web search for the MCP ``search_web`` tool.

Design rules (from the project requirements):
- This module only *searches* and returns {title, url, snippet} entries.
  It never fetches result pages, so search-result URLs can never make the
  server request arbitrary URLs (no SSRF surface).
- Failures are explicit: ``SearchUnavailable`` is raised on rate limiting,
  bot challenges, network errors or empty responses. Callers must tell the
  user search failed instead of inventing results.
- The lite DuckDuckGo endpoint is tried first (POST form), because the
  classic html endpoint frequently answers bots with HTTP 202 challenges.
  Both responses share one parser, and sponsored/internal links are dropped.
"""

import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser


class SearchUnavailable(Exception):
    """Raised when external search cannot be completed honestly."""

    def __init__(self, message, error_type="unavailable"):
        super().__init__(message)
        self.error_type = error_type


# Polite pacing: DuckDuckGo rate-limits bursts. Search runs inside the MCP
# server process (threadpool), so a lock + minimum interval keeps multiple
# concurrent app users from hammering the endpoint at once.
_fetch_lock = threading.Lock()
_last_fetch_at = 0.0
_MIN_FETCH_INTERVAL_SECONDS = 1.0

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def _clamp_max_results(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = 5
    return max(1, min(value, 10))


def _clean_url(href: str) -> str | None:
    """Resolve a DuckDuckGo result href to a real http(s) URL, or None."""
    if not href:
        return None
    href = href.strip()
    if href.startswith("//"):
        href = "https:" + href

    parsed = urllib.parse.urlparse(href)
    query = urllib.parse.parse_qs(parsed.query)

    # Redirect links carry the real target in the `uddg` parameter.
    target = query.get("uddg", [None])[0] or href
    if target.startswith("//"):
        target = "https:" + target

    target_parsed = urllib.parse.urlparse(target)
    if target_parsed.scheme not in ("http", "https"):
        return None

    host = (target_parsed.hostname or "").lower()
    # Drop DuckDuckGo ads and internal/help pages - never present them
    # to users as search sources.
    if host == "duckduckgo.com" or host.endswith(".duckduckgo.com"):
        return None
    if not host:
        return None
    return target


class _ResultParser(HTMLParser):
    """Extract organic results from DuckDuckGo lite/html markup."""

    def __init__(self, max_results: int):
        super().__init__(convert_charrefs=True)
        self.max_results = max_results
        self.results = []
        self._seen_urls = set()
        self._in_sponsored = False
        self._capture = None  # "title" | "snippet" | None
        self._current_url = None
        self._buffer = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        classes = (attr.get("class") or "").split()

        if tag == "tr":
            self._in_sponsored = "result-sponsored" in classes
            return
        if self._in_sponsored:
            return

        if tag == "a" and ("result-link" in classes or "result__a" in classes):
            self._current_url = _clean_url(attr.get("href") or "")
            self._capture = "title"
            self._buffer = []
        elif "result-snippet" in classes or "result__snippet" in classes:
            self._capture = "snippet"
            self._buffer = []

    def handle_data(self, data):
        if self._capture:
            self._buffer.append(data)

    def handle_endtag(self, tag):
        if self._capture == "title" and tag == "a":
            text = " ".join("".join(self._buffer).split())
            self._capture = None
            self._buffer = []
            if (
                self._current_url
                and text
                and self._current_url not in self._seen_urls
                and len(self.results) < self.max_results
            ):
                self._seen_urls.add(self._current_url)
                self.results.append(
                    {"title": text[:300], "url": self._current_url, "snippet": ""}
                )
            self._current_url = None
        elif self._capture == "snippet":
            text = " ".join("".join(self._buffer).split())
            self._capture = None
            self._buffer = []
            if text and self.results:
                snippet = (self.results[-1]["snippet"] + " " + text).strip()
                self.results[-1]["snippet"] = snippet[:500]


def parse_search_results(html_text: str, max_results: int = 5) -> list:
    """Pure parser (unit-testable offline with canned HTML)."""
    parser = _ResultParser(_clamp_max_results(max_results))
    try:
        parser.feed(html_text or "")
    except Exception:
        # A malformed page should yield whatever was parsed so far, which
        # is empty for a challenge page -> caller reports unavailable.
        pass
    return parser.results


def _fetch(endpoint: str, query: str, timeout: float) -> str:
    data = urllib.parse.urlencode({"q": query}).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=data,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html",
            "Accept-Language": "en-US,en;q=0.9",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read(512 * 1024).decode("utf-8", errors="replace")
    return body


def search_web_results(query: str, max_results: int = 5) -> list:
    """Search DuckDuckGo and return [{title, url, snippet}, ...].

    Raises SearchUnavailable when search fails or is rate-limited - the
    caller must never fabricate results in that case.
    """
    cleaned = " ".join(str(query or "").split())[:300]
    if len(cleaned) < 2:
        raise SearchUnavailable("Search query is too short.", "invalid_query")

    try:
        max_results = int(os.getenv("SEARCH_MAX_RESULTS", max_results))
    except (TypeError, ValueError):
        pass
    max_results = _clamp_max_results(max_results)
    timeout = float(os.getenv("SEARCH_TIMEOUT_SECONDS", "12") or 12)

    endpoints = [
        "https://lite.duckduckgo.com/lite/",
        "https://html.duckduckgo.com/html/",
    ]

    global _last_fetch_at
    with _fetch_lock:
        wait = _MIN_FETCH_INTERVAL_SECONDS - (time.monotonic() - _last_fetch_at)
        if wait > 0:
            time.sleep(wait)
        _last_fetch_at = time.monotonic()

        last_error = None
        for endpoint in endpoints:
            try:
                html_text = _fetch(endpoint, cleaned, timeout)
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    raise SearchUnavailable(
                        "DuckDuckGo rate-limited the search. Please try again shortly.",
                        "rate_limited",
                    )
                last_error = SearchUnavailable(
                    f"DuckDuckGo search failed (HTTP {exc.code}).", "http_error"
                )
                continue
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = SearchUnavailable(
                    f"Could not reach DuckDuckGo search: {exc}", "network_error"
                )
                continue

            results = parse_search_results(html_text, max_results)
            if results:
                return results

            lowered = html_text.lower()
            if "anomaly" in lowered or "challenge" in lowered or "202" in lowered[:2000]:
                last_error = SearchUnavailable(
                    "DuckDuckGo blocked the search request (bot challenge). "
                    "Please try again later.",
                    "blocked",
                )
            else:
                last_error = SearchUnavailable(
                    "DuckDuckGo returned no usable search results.",
                    "no_results",
                )

    raise last_error or SearchUnavailable("External search is unavailable.")
