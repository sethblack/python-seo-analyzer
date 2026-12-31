import pytest
from anthropic._models import FinalRequestOptions
from langchain_anthropic import ChatAnthropic
from pyseoanalyzer.llm_analyst import (
    AIAPI_NETWORK_API_URL,
    AIAPI_NETWORK_DEFAULT_MODEL,
    ANTHROPIC_DEFAULT_MODEL,
    LLMSEOEnhancer,
    ORCAROUTER_API_URL,
    ORCAROUTER_DEFAULT_MODEL,
    MARTLLM_API_URL,
    MARTLLM_DEFAULT_MODEL,
    UBERLLM_API_URL,
)


@pytest.fixture
def seo_data():
    return {
        "title": "Test Title",
        "description": "Test Description",
        "keywords": ["test", "seo"],
        "content": "This is a test content.",
    }


@pytest.fixture
def anthropic_key(monkeypatch):
    monkeypatch.delenv("ORCAROUTER_API_KEY", raising=False)
    monkeypatch.delenv("UBERLLM_API_KEY", raising=False)
    monkeypatch.delenv("MARTLLM_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")


@pytest.fixture
def orcarouter_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ORCAROUTER_API_KEY", "sk-orca-test")


def test_init_uses_anthropic(anthropic_key):
    enhancer = LLMSEOEnhancer()
    assert isinstance(enhancer.llm, ChatAnthropic)
    assert enhancer.llm.model == ANTHROPIC_DEFAULT_MODEL
    assert enhancer.llm.model != "claude-3-sonnet-20240229"
    assert enhancer.llm.temperature == 0


def test_init_anthropic_honors_model_override(anthropic_key, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-opus-4-6")
    enhancer = LLMSEOEnhancer()
    assert enhancer.llm.model == "claude-opus-4-6"


def test_init_uses_orcarouter_when_configured(orcarouter_key):
    enhancer = LLMSEOEnhancer()
    assert isinstance(enhancer.llm, ChatAnthropic)
    assert enhancer.llm.model == ORCAROUTER_DEFAULT_MODEL
    assert enhancer.llm.anthropic_api_url == ORCAROUTER_API_URL
    assert enhancer.llm.temperature == 0


def test_init_orcarouter_honors_model_override(orcarouter_key, monkeypatch):
    monkeypatch.setenv("ORCAROUTER_MODEL", "openai/gpt-4o")
    enhancer = LLMSEOEnhancer()
    assert enhancer.llm.model == "openai/gpt-4o"
    assert enhancer.llm.anthropic_api_url == ORCAROUTER_API_URL


@pytest.fixture
def martllm_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ORCAROUTER_API_KEY", raising=False)
    monkeypatch.delenv("UBERLLM_API_KEY", raising=False)
    monkeypatch.delenv("UBERLLM_MODEL", raising=False)
    monkeypatch.delenv("MARTLLM_MODEL", raising=False)
    monkeypatch.setenv("MARTLLM_API_KEY", "ull_test")


def test_init_uses_martllm_when_configured(martllm_key):
    enhancer = LLMSEOEnhancer()
    assert isinstance(enhancer.llm, ChatAnthropic)
    assert enhancer.llm.model == MARTLLM_DEFAULT_MODEL
    assert enhancer.llm.anthropic_api_url == MARTLLM_API_URL
    assert enhancer.llm.temperature == 0


def test_init_martllm_honors_model_override(martllm_key, monkeypatch):
    monkeypatch.setenv("MARTLLM_MODEL", "google/gemini-3.7-flash")
    enhancer = LLMSEOEnhancer()
    assert enhancer.llm.model == "google/gemini-3.7-flash"
    assert enhancer.llm.anthropic_api_url == MARTLLM_API_URL


def test_init_old_uberllm_variables_still_work(martllm_key, monkeypatch):
    monkeypatch.delenv("MARTLLM_API_KEY", raising=False)
    monkeypatch.setenv("UBERLLM_API_KEY", "ull_test")
    monkeypatch.setenv("UBERLLM_MODEL", "google/gemini-3.7-flash")
    enhancer = LLMSEOEnhancer()
    assert enhancer.llm.model == "google/gemini-3.7-flash"
    assert enhancer.llm.anthropic_api_url == UBERLLM_API_URL == MARTLLM_API_URL


def test_init_orcarouter_wins_when_both_keys_set(martllm_key, monkeypatch):
    monkeypatch.setenv("ORCAROUTER_API_KEY", "sk-orca-test")
    enhancer = LLMSEOEnhancer()
    assert enhancer.llm.anthropic_api_url == ORCAROUTER_API_URL


@pytest.fixture
def aiapi_network_key(monkeypatch):
    for name in (
        "ANTHROPIC_API_KEY",
        "ORCAROUTER_API_KEY",
        "MARTLLM_API_KEY",
        "UBERLLM_API_KEY",
        "AIAPI_NETWORK_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AIAPI_NETWORK_API_KEY", "aiapi_test")


def test_init_uses_aiapi_network_when_configured(aiapi_network_key):
    enhancer = LLMSEOEnhancer()
    assert isinstance(enhancer.llm, ChatAnthropic)
    assert enhancer.llm.model == AIAPI_NETWORK_DEFAULT_MODEL
    assert enhancer.llm.anthropic_api_url == AIAPI_NETWORK_API_URL
    assert enhancer.llm.anthropic_api_key.get_secret_value() == "aiapi_test"
    assert enhancer.llm.temperature == 0


def test_init_aiapi_network_honors_model_override(aiapi_network_key, monkeypatch):
    monkeypatch.setenv("AIAPI_NETWORK_MODEL", "glm-5.3-flash")
    enhancer = LLMSEOEnhancer()
    assert enhancer.llm.model == "glm-5.3-flash"
    assert enhancer.llm.anthropic_api_url == AIAPI_NETWORK_API_URL


def test_init_aiapi_network_ignores_anthropic_custom_headers(
    aiapi_network_key, monkeypatch
):
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "other-token")
    monkeypatch.setenv(
        "ANTHROPIC_CUSTOM_HEADERS",
        "x-api-key: other-key\nAuthorization: Bearer other-key\nX-Tenant: other",
    )
    enhancer = LLMSEOEnhancer()
    for client in (enhancer.llm._client, enhancer.llm._async_client):
        headers = client._build_request(
            FinalRequestOptions(method="post", url="/v1/messages", json_data={})
        ).headers
        assert headers.get_list("x-api-key") == ["aiapi_test"]
        assert "authorization" not in headers
        assert "x-tenant" not in headers


@pytest.mark.parametrize(
    "name", ["ANTHROPIC_API_KEY", "ORCAROUTER_API_KEY", "MARTLLM_API_KEY"]
)
def test_init_other_keys_win_over_aiapi_network(aiapi_network_key, monkeypatch, name):
    monkeypatch.setenv(name, "sk-other-test")
    enhancer = LLMSEOEnhancer()
    assert enhancer.llm.anthropic_api_url != AIAPI_NETWORK_API_URL
    assert enhancer.llm.anthropic_api_key.get_secret_value() == "sk-other-test"


@pytest.mark.asyncio
async def test_enhance_seo_analysis(anthropic_key, seo_data):
    enhancer = LLMSEOEnhancer()
    result = await enhancer.enhance_seo_analysis(seo_data)

    assert "summary" in result

    assert "entity_analysis" in result["detailed_analysis"]
    assert "credibility_analysis" in result["detailed_analysis"]
    assert "conversation_analysis" in result["detailed_analysis"]
    assert "cross_platform_presence" in result["detailed_analysis"]
    assert "recommendations" in result["detailed_analysis"]
