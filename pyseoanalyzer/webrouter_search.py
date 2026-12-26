"""Live web search results for the AI optimization pass, through WebRouter.

The AI optimization pass asks the model how visible a page is on search
engines, but the model only sees the crawled page, so it has to guess.
WebRouter (https://github.com/Nimbleway/webrouter) runs a web search without an
API key; setting ``WEBROUTER_SEARCH=1`` searches the page title and adds the
results to the data the chains analyze, including where the page's own site
shows up.

The router is built with ``use_environment=False``, so it never reads provider
API keys from the environment: the search stays on WebRouter's keyless backend
and nothing is billed to a key that happens to be set for something else.
"""

import os
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

DEFAULT_MAX_RESULTS = 10
SEARCH_TIMEOUT = 30
SNIPPET_LENGTH = 300

_TRUTHY = {"1", "true", "yes", "on"}


def webrouter_search_enabled() -> bool:
    """Whether the user turned on live search results with WEBROUTER_SEARCH."""
    return os.environ.get("WEBROUTER_SEARCH", "").strip().lower() in _TRUTHY


def _import_webrouter():
    try:
        import web_router
    except ImportError as exc:
        raise ImportError(
            "WEBROUTER_SEARCH is set but the webrouter package is not installed. "
            "Install it with: pip install 'pyseoanalyzer[webrouter]'"
        ) from exc
    return web_router


def _host(url: str) -> str:
    host = urlsplit(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def _same_site(url: str, site_host: str) -> bool:
    host = _host(url)
    return bool(site_host) and (host == site_host or host.endswith("." + site_host))


def search_presence(
    url: str,
    query: Optional[str] = None,
    max_results: int = DEFAULT_MAX_RESULTS,
    router: Any = None,
) -> Dict[str, Any]:
    """Search ``query`` (the page title, else the site's host) and report the
    results and the first position held by the page's own site.

    A failed search returns an ``error`` entry instead of raising, so the AI
    optimization pass still runs on the crawled data alone.
    """
    web_router = _import_webrouter()
    site_host = _host(url)
    query = (query or "").strip() or site_host
    if router is None:
        router = web_router.WebRouter(use_environment=False)

    try:
        response = router.search(
            query, max_results=max_results, timeout=SEARCH_TIMEOUT
        )
    except web_router.WebRouterError as exc:
        return {"query": query, "error": str(exc), "results": []}

    results: List[Dict[str, Any]] = []
    site_position = None
    for position, result in enumerate(response.results, start=1):
        same_site = _same_site(result.url, site_host)
        if same_site and site_position is None:
            site_position = position
        results.append(
            {
                "position": position,
                "url": result.url,
                "title": result.title or "",
                "snippet": (result.description or "")[:SNIPPET_LENGTH],
                "same_site": same_site,
            }
        )

    return {
        "query": query,
        "site": site_host,
        "site_position": site_position,
        "results": results,
    }
