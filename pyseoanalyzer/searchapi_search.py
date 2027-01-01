"""Google results for the AI optimization pass, through SearchApi.

This is an alternative to ``webrouter_search`` and returns the same kind of
``search_presence`` entry. Setting ``SEARCHAPI_SEARCH=1`` and
``SEARCHAPI_API_KEY`` searches the page title on Google with SearchApi
(https://www.searchapi.io). A key alone does nothing, so one that is set for
another tool is never used by surprise.
"""

import json
import os
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from urllib3 import Timeout
from urllib3.exceptions import HTTPError

from .http import http
from .webrouter_search import (
    _TRUTHY,
    DEFAULT_MAX_RESULTS,
    SEARCH_TIMEOUT,
    SNIPPET_LENGTH,
    _host,
    _same_site,
)

API_URL = "https://www.searchapi.io/api/v1/search"

# How a 200 answer says, in its "error" field, that Google found nothing.
_NO_RESULTS = "didn't return any results"


class SearchApiError(Exception):
    """A search that failed. The message never contains the API key."""


def searchapi_search_enabled() -> bool:
    """Whether the user turned on Google results with SEARCHAPI_SEARCH."""
    return os.environ.get("SEARCHAPI_SEARCH", "").strip().lower() in _TRUTHY


def _search(query: str) -> List[Any]:
    """Return the organic results of one Google search."""
    api_key = os.environ.get("SEARCHAPI_API_KEY", "").strip()
    if not api_key:
        raise SearchApiError("SEARCHAPI_SEARCH is set but SEARCHAPI_API_KEY is not")

    try:
        response = http.http.request(
            "GET",
            API_URL,
            fields={"engine": "google", "q": query},
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=Timeout(total=SEARCH_TIMEOUT),
            retries=False,
            redirect=False,
        )
    except HTTPError as exc:
        raise SearchApiError(
            f"SearchApi request failed: {type(exc).__name__}"
        ) from None

    if response.status == 401:
        raise SearchApiError("SearchApi rejected SEARCHAPI_API_KEY")
    if response.status != 200:
        raise SearchApiError(f"SearchApi returned HTTP {response.status}")

    try:
        body = json.loads(response.data)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise SearchApiError("SearchApi returned an unreadable answer")

    error = body.get("error")
    if isinstance(error, str) and _NO_RESULTS in error:
        return []
    rows = body.get("organic_results")
    if not error and isinstance(rows, list):
        return rows
    metadata = body.get("search_metadata")
    status = metadata.get("status") if isinstance(metadata, dict) else None
    if not error and rows is None and status == "Success":
        return []
    raise SearchApiError("SearchApi could not complete the search")


def _text(row: Dict[str, Any], field: str) -> str:
    value = row.get(field)
    return value.strip() if isinstance(value, str) else ""


def _result_host(url: str, domain: str) -> str:
    """The host of a result, or "" when Google does not say which site it is.

    Some results only carry a ``google.com/goto`` redirect. The ``domain``
    field usually names the site behind it.
    """
    if _host(url) == "google.com" and urlsplit(url).path == "/goto":
        return _host(f"//{domain}")
    return _host(url)


def searchapi_presence(
    url: str,
    query: Optional[str] = None,
    max_results: int = DEFAULT_MAX_RESULTS,
) -> Dict[str, Any]:
    """Search ``query`` (the page title, else the site's host) on Google and
    report the results and the first position held by the page's own site.

    Only text fields are copied, because a result also carries its favicon and
    thumbnail as base64 images. ``same_site`` is None when the site behind a
    redirect is unknown. A failed search returns an ``error`` entry instead of
    raising, so the AI optimization pass still runs on the crawled data alone.
    """
    site_host = _host(url)
    query = (query or "").strip() or site_host
    try:
        rows = _search(query)
    except SearchApiError as exc:
        return {"query": query, "error": str(exc), "results": []}

    results: List[Dict[str, Any]] = []
    site_position = None
    for index, row in enumerate(rows[:max_results], start=1):
        link = _text(row, "link") if isinstance(row, dict) else ""
        if not link.startswith(("https://", "http://")):
            continue
        position = row.get("position")
        if not isinstance(position, int):
            position = index
        host = _result_host(link, _text(row, "domain"))
        same_site = _same_site(f"//{host}", site_host) if host else None
        if same_site and site_position is None:
            site_position = position
        results.append(
            {
                "position": position,
                "url": link,
                "site": host,
                "title": _text(row, "title"),
                "snippet": _text(row, "snippet")[:SNIPPET_LENGTH],
                "same_site": same_site,
            }
        )

    return {
        "query": query,
        "site": site_host,
        "site_position": site_position,
        "results": results,
    }
