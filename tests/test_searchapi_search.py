import json
from types import SimpleNamespace

import pytest
from urllib3.exceptions import ReadTimeoutError

from pyseoanalyzer import page, searchapi_search
from pyseoanalyzer.searchapi_search import (
    searchapi_presence,
    searchapi_search_enabled,
)

KEY = "fake-searchapi-key"
IMAGE = "data:image/png;base64,iVBORw0KGgo="
GOTO = "https://www.google.com/goto?url=CAESabc"


def _row(position, link, **fields):
    return {
        "position": position,
        "link": link,
        "title": "A title",
        "snippet": "A snippet",
        **fields,
    }


@pytest.fixture
def request_mock(mocker, monkeypatch):
    """Replace the HTTP call, so no test reaches the network."""
    monkeypatch.setenv("SEARCHAPI_API_KEY", KEY)
    return mocker.patch.object(searchapi_search.http.http, "request")


def _answer(request_mock, body, status=200):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    request_mock.return_value = SimpleNamespace(status=status, data=data)


@pytest.mark.parametrize("value", ["1", "true", "YES", " on "])
def test_enabled_for_truthy_values(monkeypatch, value):
    monkeypatch.setenv("SEARCHAPI_SEARCH", value)
    assert searchapi_search_enabled()


@pytest.mark.parametrize("value", ["", "0", "false", "no"])
def test_disabled_otherwise(monkeypatch, value):
    monkeypatch.setenv("SEARCHAPI_SEARCH", value)
    assert not searchapi_search_enabled()


def test_a_key_alone_does_not_enable_it(monkeypatch):
    monkeypatch.delenv("SEARCHAPI_SEARCH", raising=False)
    monkeypatch.setenv("SEARCHAPI_API_KEY", KEY)
    assert not searchapi_search_enabled()


def test_sends_the_title_and_keeps_the_key_in_the_header(request_mock):
    _answer(request_mock, {"organic_results": []})

    searchapi_presence("https://example.com/", "Example")

    request_mock.assert_called_once()
    args, kwargs = request_mock.call_args
    assert args == ("GET", "https://www.searchapi.io/api/v1/search")
    assert kwargs["fields"] == {"engine": "google", "q": "Example"}
    assert kwargs["headers"] == {"Authorization": f"Bearer {KEY}"}
    assert kwargs["timeout"].total == 30
    assert kwargs["redirect"] is False
    assert kwargs["retries"] is False


def test_falls_back_to_host_without_title(request_mock):
    _answer(request_mock, {"organic_results": []})

    presence = searchapi_presence("https://www.example.com:8443/a", "  ")

    assert presence["query"] == "example.com"


def test_reports_results_and_own_site_position(request_mock):
    _answer(
        request_mock,
        {
            "organic_results": [
                _row(1, "https://other.org/review", snippet="x" * 400),
                _row(3, "https://blog.example.com/post", title=None, snippet=None),
                _row(4, "https://notexample.com/"),
            ]
        },
    )

    presence = searchapi_presence("https://www.example.com/page", "Example page")

    assert presence["site"] == "example.com"
    assert presence["site_position"] == 3
    assert [r["position"] for r in presence["results"]] == [1, 3, 4]
    assert [r["same_site"] for r in presence["results"]] == [False, True, False]
    assert len(presence["results"][0]["snippet"]) == 300
    assert presence["results"][1]["title"] == ""
    assert presence["results"][1]["snippet"] == ""


def test_redirect_links_are_matched_by_the_site_behind_them(request_mock):
    _answer(
        request_mock,
        {
            "organic_results": [
                _row(1, GOTO),
                _row(2, GOTO, domain="other.org"),
                _row(3, GOTO, domain="www.example.com"),
            ]
        },
    )

    presence = searchapi_presence("https://example.com/", "Example")

    assert presence["site_position"] == 3
    assert [r["site"] for r in presence["results"]] == ["", "other.org", "example.com"]
    assert [r["same_site"] for r in presence["results"]] == [None, False, True]


def test_base64_images_are_never_copied(request_mock):
    _answer(
        request_mock,
        {
            "knowledge_graph": {"image": IMAGE},
            "organic_results": [
                _row(
                    1,
                    "https://example.com/",
                    favicon=IMAGE,
                    thumbnail=IMAGE,
                    sitelinks={"inline": [{"image": IMAGE}]},
                ),
                _row(2, IMAGE),
                "not a result",
            ],
        },
    )

    presence = searchapi_presence("https://example.com/", "Example")

    assert "data:image" not in json.dumps(presence)
    assert presence["results"] == [
        {
            "position": 1,
            "url": "https://example.com/",
            "site": "example.com",
            "title": "A title",
            "snippet": "A snippet",
            "same_site": True,
        }
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"error": "Google didn't return any results."},
        {"search_metadata": {"status": "Success"}},
    ],
)
def test_an_empty_search_is_not_an_error(request_mock, body):
    _answer(request_mock, body)

    presence = searchapi_presence("https://example.com/", "Example")

    assert presence == {
        "query": "Example",
        "site": "example.com",
        "site_position": None,
        "results": [],
    }


@pytest.mark.parametrize(
    "status, body, message",
    [
        (401, {"error": f"bad {KEY}"}, "rejected SEARCHAPI_API_KEY"),
        (429, {"error": f"slow down {KEY}"}, "HTTP 429"),
        (302, b"", "HTTP 302"),
        (200, {"error": f"broke {KEY}"}, "could not complete"),
        (200, {"search_metadata": {"status": "Error"}}, "could not complete"),
        (200, b"<html>", "unreadable"),
        (200, [], "unreadable"),
    ],
)
def test_a_failed_search_returns_an_error(request_mock, status, body, message):
    _answer(request_mock, body, status)

    presence = searchapi_presence("https://example.com/", "Example")

    assert message in presence["error"]
    assert KEY not in presence["error"]
    assert presence["results"] == []


def test_a_timeout_returns_an_error(request_mock):
    request_mock.side_effect = ReadTimeoutError(None, None, f"timed out {KEY}")

    presence = searchapi_presence("https://example.com/", "Example")

    assert presence["error"] == "SearchApi request failed: ReadTimeoutError"


def test_a_missing_key_makes_no_request(request_mock, monkeypatch):
    monkeypatch.delenv("SEARCHAPI_API_KEY")

    presence = searchapi_presence("https://example.com/", "Example")

    assert "SEARCHAPI_API_KEY is not" in presence["error"]
    request_mock.assert_not_called()


class FakeEnhancer:
    seen = None

    async def enhance_seo_analysis(self, seo_data):
        FakeEnhancer.seen = seo_data
        return {"summary": {}}


@pytest.mark.parametrize("webrouter", ["", "1"])
def test_page_uses_searchapi_when_enabled(mocker, monkeypatch, webrouter):
    monkeypatch.setenv("SEARCHAPI_SEARCH", "1")
    monkeypatch.setenv("WEBROUTER_SEARCH", webrouter)
    presence = {"query": "Example Domain", "results": []}
    search = mocker.patch.object(page, "searchapi_presence", return_value=presence)
    other = mocker.patch.object(page, "search_presence")
    mocker.patch.object(page, "LLMSEOEnhancer", FakeEnhancer)
    p = page.Page(url="https://example.com/", base_domain="https://example.com/")
    p.title = "Example Domain"
    p.content = {"title": "Example Domain"}

    p.use_llm_analyzer()

    search.assert_called_once_with("https://example.com/", "Example Domain")
    other.assert_not_called()
    assert FakeEnhancer.seen == {
        "title": "Example Domain",
        "search_presence": presence,
    }
    assert "search_presence" not in p.content
