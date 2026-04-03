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


# --- OpenAI adapter tests ---


@pytest.fixture
def mock_openai_response():
    response = MagicMock()
    response.choices = [MagicMock()]
    response.choices[0].message.content = "OpenAI generated text"
    response.usage.prompt_tokens = 100
    response.usage.completion_tokens = 40
    response.model = "gpt-4o"
    return response


@pytest.fixture
def mock_openai_client(mock_openai_response):
    client = AsyncMock()
    client.chat.completions.create = AsyncMock(return_value=mock_openai_response)
    return client


@pytest.mark.asyncio
async def test_openai_generate_success(mock_openai_client):
    from assay.providers.openai import OpenAIProvider

    provider = OpenAIProvider(client=mock_openai_client)
    result = await provider.generate(
        model="gpt-4o",
        system_prompt="You are helpful.",
        user_prompt="Tell me a fact.",
    )

    assert isinstance(result, GenerateResult)
    assert result.content == "OpenAI generated text"
    assert result.input_tokens == 100
    assert result.output_tokens == 40
    assert result.model == "gpt-4o"
    assert result.provider == "openai"

    mock_openai_client.chat.completions.create.assert_called_once()
    call_kwargs = mock_openai_client.chat.completions.create.call_args[1]
    assert call_kwargs["model"] == "gpt-4o"
    assert call_kwargs["messages"] == [
        {"role": "system", "content": "You are helpful."},
        {"role": "user", "content": "Tell me a fact."},
    ]


@pytest.mark.asyncio
async def test_openai_generate_no_system_prompt(mock_openai_client):
    from assay.providers.openai import OpenAIProvider

    provider = OpenAIProvider(client=mock_openai_client)
    await provider.generate(
        model="gpt-4o",
        system_prompt=None,
        user_prompt="Tell me a fact.",
    )

    call_kwargs = mock_openai_client.chat.completions.create.call_args[1]
    assert call_kwargs["messages"] == [
        {"role": "user", "content": "Tell me a fact."},
    ]


@pytest.mark.asyncio
async def test_openai_generate_auth_error(mock_openai_client):
    from assay.providers.openai import OpenAIProvider
    import openai

    mock_openai_client.chat.completions.create.side_effect = openai.AuthenticationError(
        message="Invalid API key",
        response=MagicMock(status_code=401),
        body=None,
    )

    provider = OpenAIProvider(client=mock_openai_client)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="gpt-4o",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.provider == "openai"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_openai_generate_rate_limit_error(mock_openai_client):
    from assay.providers.openai import OpenAIProvider
    import openai

    mock_openai_client.chat.completions.create.side_effect = openai.RateLimitError(
        message="Rate limit exceeded",
        response=MagicMock(status_code=429),
        body=None,
    )

    provider = OpenAIProvider(client=mock_openai_client)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="gpt-4o",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.provider == "openai"
    assert exc_info.value.retryable is True


# --- Google Gemini adapter tests ---


@pytest.fixture
def mock_google_response():
    response = MagicMock()
    response.text = "Gemini generated text"
    response.usage_metadata.prompt_token_count = 80
    response.usage_metadata.candidates_token_count = 30
    return response


@pytest.fixture
def mock_google_model(mock_google_response):
    model = AsyncMock()
    model.generate_content_async = AsyncMock(return_value=mock_google_response)
    model.model_name = "models/gemini-2.0-flash"
    return model


@pytest.mark.asyncio
async def test_google_generate_success(mock_google_model):
    from assay.providers.google import GoogleProvider

    provider = GoogleProvider(model=mock_google_model)
    result = await provider.generate(
        model="gemini-2.0-flash",
        system_prompt="You are helpful.",
        user_prompt="Tell me a fact.",
    )

    assert isinstance(result, GenerateResult)
    assert result.content == "Gemini generated text"
    assert result.input_tokens == 80
    assert result.output_tokens == 30
    assert result.provider == "google"

    mock_google_model.generate_content_async.assert_called_once_with("Tell me a fact.")


@pytest.mark.asyncio
async def test_google_generate_no_system_prompt(mock_google_model):
    from assay.providers.google import GoogleProvider

    provider = GoogleProvider(model=mock_google_model)
    result = await provider.generate(
        model="gemini-2.0-flash",
        system_prompt=None,
        user_prompt="Tell me a fact.",
    )

    assert result.content == "Gemini generated text"
    mock_google_model.generate_content_async.assert_called_once_with("Tell me a fact.")


@pytest.mark.asyncio
async def test_google_generate_api_error():
    from assay.providers.google import GoogleProvider
    from google.api_core import exceptions as google_exceptions

    model = AsyncMock()
    model.model_name = "models/gemini-2.0-flash"
    model.generate_content_async = AsyncMock(
        side_effect=google_exceptions.GoogleAPICallError("Service unavailable")
    )

    provider = GoogleProvider(model=model)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="gemini-2.0-flash",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.provider == "google"
    assert exc_info.value.retryable is True
