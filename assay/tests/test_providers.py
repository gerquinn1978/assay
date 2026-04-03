import pytest
from unittest.mock import AsyncMock, MagicMock

from assay.providers.base import GenerateResult, StreamChunk
from assay.errors import ProviderError


# --- Base types tests ---


def test_generate_result_fields():
    result = GenerateResult(
        content="Hello world",
        input_tokens=10,
        output_tokens=5,
        model="claude-sonnet-4-20250514",
        provider="anthropic",
    )
    assert result.content == "Hello world"
    assert result.input_tokens == 10
    assert result.output_tokens == 5
    assert result.model == "claude-sonnet-4-20250514"
    assert result.provider == "anthropic"


def test_stream_chunk_fields():
    chunk = StreamChunk(
        content="partial",
        input_tokens=10,
        output_tokens=3,
        done=False,
    )
    assert chunk.content == "partial"
    assert chunk.done is False


def test_stream_chunk_done():
    chunk = StreamChunk(content="", input_tokens=10, output_tokens=20, done=True)
    assert chunk.done is True


# --- Anthropic adapter tests ---


@pytest.fixture
def mock_anthropic_response():
    response = MagicMock()
    response.content = [MagicMock(text="Generated text response")]
    response.usage.input_tokens = 150
    response.usage.output_tokens = 50
    response.model = "claude-sonnet-4-20250514"
    return response


@pytest.fixture
def mock_anthropic_client(mock_anthropic_response):
    client = AsyncMock()
    client.messages.create = AsyncMock(return_value=mock_anthropic_response)
    return client


@pytest.mark.asyncio
async def test_anthropic_generate_success(mock_anthropic_client, mock_anthropic_response):
    from assay.providers.anthropic import AnthropicProvider

    provider = AnthropicProvider(client=mock_anthropic_client)
    result = await provider.generate(
        model="claude-sonnet-4-20250514",
        system_prompt="You are a writer.",
        user_prompt="Write an essay.",
    )

    assert isinstance(result, GenerateResult)
    assert result.content == "Generated text response"
    assert result.input_tokens == 150
    assert result.output_tokens == 50
    assert result.provider == "anthropic"

    mock_anthropic_client.messages.create.assert_called_once()
    call_kwargs = mock_anthropic_client.messages.create.call_args[1]
    assert call_kwargs["model"] == "claude-sonnet-4-20250514"
    assert call_kwargs["system"] == "You are a writer."
    assert call_kwargs["messages"] == [{"role": "user", "content": "Write an essay."}]


@pytest.mark.asyncio
async def test_anthropic_generate_no_system_prompt(mock_anthropic_client):
    from assay.providers.anthropic import AnthropicProvider

    provider = AnthropicProvider(client=mock_anthropic_client)
    await provider.generate(
        model="claude-sonnet-4-20250514",
        system_prompt=None,
        user_prompt="Write something.",
    )

    call_kwargs = mock_anthropic_client.messages.create.call_args[1]
    assert "system" not in call_kwargs


@pytest.mark.asyncio
async def test_anthropic_generate_auth_error(mock_anthropic_client):
    from assay.providers.anthropic import AnthropicProvider
    import anthropic

    mock_anthropic_client.messages.create.side_effect = anthropic.AuthenticationError(
        message="Invalid API key",
        response=MagicMock(status_code=401),
        body=None,
    )

    provider = AnthropicProvider(client=mock_anthropic_client)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="claude-sonnet-4-20250514",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.provider == "anthropic"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_anthropic_generate_rate_limit_error(mock_anthropic_client):
    from assay.providers.anthropic import AnthropicProvider
    import anthropic

    mock_anthropic_client.messages.create.side_effect = anthropic.RateLimitError(
        message="Rate limit exceeded",
        response=MagicMock(status_code=429),
        body=None,
    )

    provider = AnthropicProvider(client=mock_anthropic_client)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="claude-sonnet-4-20250514",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.provider == "anthropic"
    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_anthropic_generate_api_error_is_retryable(mock_anthropic_client):
    from assay.providers.anthropic import AnthropicProvider
    import anthropic

    mock_anthropic_client.messages.create.side_effect = anthropic.APIStatusError(
        message="Internal server error",
        response=MagicMock(status_code=500),
        body=None,
    )

    provider = AnthropicProvider(client=mock_anthropic_client)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="claude-sonnet-4-20250514",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.retryable is True
