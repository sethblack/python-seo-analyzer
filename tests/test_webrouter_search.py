import sys
import types
from types import SimpleNamespace
from unittest import mock

import pytest

from pyseoanalyzer import page
from pyseoanalyzer.webrouter_search import (
    DEFAULT_MAX_RESULTS,
    search_presence,
    webrouter_search_enabled,
)


class FakeWebRouterError(Exception):
    pass


def _result(url, title="A title", description="A snippet"):
    return SimpleNamespace(url=url, title=title, description=description)


@pytest.fixture
def fake_web_router(monkeypatch):
    """A stand-in web_router module so the tests run without the optional extra."""
    fake = types.ModuleType("web_router")
    fake.WebRouterError = FakeWebRouterError
    fake.router = mock.MagicMock(name="WebRouter()")
    fake.WebRouter = mock.MagicMock(name="WebRouter", return_value=fake.router)
    monkeypatch.setitem(sys.modules, "web_router", fake)
    return fake


@pytest.mark.parametrize("value", ["1", "true", "YES", " on "])
def test_enabled_for_truthy_values(monkeypatch, value):
    monkeypatch.setenv("WEBROUTER_SEARCH", value)
    assert webrouter_search_enabled()


@pytest.mark.parametrize("value", ["", "0", "false", "no"])
def test_disabled_otherwise(monkeypatch, value):
    monkeypatch.setenv("WEBROUTER_SEARCH", value)
    assert not webrouter_search_enabled()


def test_disabled_when_unset(monkeypatch):
    monkeypatch.delenv("WEBROUTER_SEARCH", raising=False)
    assert not webrouter_search_enabled()


def test_router_ignores_environment_keys(fake_web_router):
    fake_web_router.router.search.return_value = SimpleNamespace(results=[])

    search_presence("https://example.com/", "Example")

    fake_web_router.WebRouter.assert_called_once_with(use_environment=False)
    fake_web_router.router.search.assert_called_once_with(
        "Example", max_results=DEFAULT_MAX_RESULTS, timeout=30
    )


def test_reports_results_and_own_site_position(fake_web_router):
    fake_web_router.router.search.return_value = SimpleNamespace(
        results=[
            _result("https://other.org/review", description="x" * 400),
            _result("https://blog.example.com/post", title=None, description=None),
            _result("https://www.example.com/"),
        ]
    )

    presence = search_presence("https://www.example.com/page", "Example page")

    assert presence["query"] == "Example page"
    assert presence["site"] == "example.com"
    assert presence["site_position"] == 2
    assert [r["same_site"] for r in presence["results"]] == [False, True, True]
    assert [r["position"] for r in presence["results"]] == [1, 2, 3]
    assert len(presence["results"][0]["snippet"]) == 300
    assert presence["results"][1]["title"] == ""
    assert presence["results"][1]["snippet"] == ""


def test_lookalike_domain_is_not_same_site(fake_web_router):
    fake_web_router.router.search.return_value = SimpleNamespace(
        results=[_result("https://notexample.com/")]
    )

    presence = search_presence("https://example.com/", "Example")

    assert presence["site_position"] is None
    assert presence["results"][0]["same_site"] is False


def test_falls_back_to_host_without_title(fake_web_router):
    router = mock.MagicMock()
    router.search.return_value = SimpleNamespace(results=[])

    presence = search_presence("https://www.example.com:8443/a", "  ", router=router)

    assert presence["query"] == "example.com"
    router.search.assert_called_once()
    fake_web_router.WebRouter.assert_not_called()


def test_search_failure_returns_error(fake_web_router):
    fake_web_router.router.search.side_effect = FakeWebRouterError("all failed")

    presence = search_presence("https://example.com/", "Example")

    assert presence == {"query": "Example", "error": "all failed", "results": []}


def test_missing_package_explains_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "web_router", None)

    with pytest.raises(ImportError, match=r"pyseoanalyzer\[webrouter\]"):
        search_presence("https://example.com/", "Example")


class FakeEnhancer:
    seen = None

    async def enhance_seo_analysis(self, seo_data):
        FakeEnhancer.seen = seo_data
        return {"summary": {}}


def _llm_page(mocker):
    mocker.patch.object(page, "LLMSEOEnhancer", FakeEnhancer)
    p = page.Page(url="https://example.com/", base_domain="https://example.com/")
    p.title = "Example Domain"
    p.content = {"title": "Example Domain", "text": "Hello"}
    return p


def test_page_adds_search_presence_when_enabled(mocker, monkeypatch):
    monkeypatch.setenv("WEBROUTER_SEARCH", "1")
    presence = {"query": "Example Domain", "results": []}
    search = mocker.patch.object(page, "search_presence", return_value=presence)
    p = _llm_page(mocker)

    assert p.use_llm_analyzer() == {"summary": {}}

    search.assert_called_once_with("https://example.com/", "Example Domain")
    assert FakeEnhancer.seen == {
        "title": "Example Domain",
        "text": "Hello",
        "search_presence": presence,
    }
    assert "search_presence" not in p.content


def test_page_skips_search_by_default(mocker, monkeypatch):
    monkeypatch.delenv("WEBROUTER_SEARCH", raising=False)
    search = mocker.patch.object(page, "search_presence")
    p = _llm_page(mocker)

    p.use_llm_analyzer()

    search.assert_not_called()
    assert FakeEnhancer.seen == {"title": "Example Domain", "text": "Hello"}
