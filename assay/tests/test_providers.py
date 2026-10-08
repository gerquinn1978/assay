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
    response.content = [MagicMock(type="text", text="Generated text response")]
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
def mock_google_client(mock_google_response):
    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(return_value=mock_google_response)
    return client


@pytest.mark.asyncio
async def test_google_generate_success(mock_google_client):
    from assay.providers.google import GoogleProvider

    provider = GoogleProvider(client=mock_google_client)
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

    mock_google_client.aio.models.generate_content.assert_called_once()
    call_kwargs = mock_google_client.aio.models.generate_content.call_args[1]
    assert call_kwargs["model"] == "gemini-2.0-flash"
    assert call_kwargs["contents"] == "Tell me a fact."


@pytest.mark.asyncio
async def test_google_generate_no_system_prompt(mock_google_client):
    from assay.providers.google import GoogleProvider

    provider = GoogleProvider(client=mock_google_client)
    result = await provider.generate(
        model="gemini-2.0-flash",
        system_prompt=None,
        user_prompt="Tell me a fact.",
    )

    assert result.content == "Gemini generated text"
    mock_google_client.aio.models.generate_content.assert_called_once()


@pytest.mark.asyncio
async def test_google_generate_server_error_is_retryable():
    from assay.providers.google import GoogleProvider
    from google.genai import errors as genai_errors

    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(
        side_effect=genai_errors.ServerError(500, {"error": "Service unavailable"})
    )

    provider = GoogleProvider(client=client)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="gemini-2.0-flash",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.provider == "google"
    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_google_generate_client_error_not_retryable():
    from assay.providers.google import GoogleProvider
    from google.genai import errors as genai_errors

    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(
        side_effect=genai_errors.ClientError(400, {"error": "Invalid request"})
    )

    provider = GoogleProvider(client=client)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="gemini-2.0-flash",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.provider == "google"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_google_generate_timeout_is_retryable():
    """A transport-level timeout is wrapped as a retryable ProviderError.

    The google-genai SDK does not normalise transport errors: with the aiohttp
    transport a request timeout surfaces as a bare asyncio.TimeoutError (the
    builtin TimeoutError), not an httpx error. It must not escape uncaught.
    """
    from assay.providers.google import GoogleProvider

    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(side_effect=TimeoutError("timed out"))

    provider = GoogleProvider(client=client)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="gemini-2.0-flash",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.provider == "google"
    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_google_generate_connection_error_is_retryable():
    """A transport-level connection drop is wrapped as a retryable ProviderError."""
    from assay.providers.google import GoogleProvider

    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(
        side_effect=ConnectionError("connection reset")
    )

    provider = GoogleProvider(client=client)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            model="gemini-2.0-flash",
            system_prompt=None,
            user_prompt="test",
        )

    assert exc_info.value.provider == "google"
    assert exc_info.value.retryable is True


# --- Streaming tests ---


@pytest.mark.asyncio
async def test_anthropic_generate_stream_success():
    """AnthropicProvider.generate_stream yields chunks and a done sentinel."""
    from assay.providers.anthropic import AnthropicProvider

    # Build mock events
    message_start_event = MagicMock()
    message_start_event.type = "message_start"
    message_start_event.message.usage.input_tokens = 100

    delta_event = MagicMock()
    delta_event.type = "content_block_delta"
    delta_event.delta.text = "Hello world"

    message_delta_event = MagicMock()
    message_delta_event.type = "message_delta"
    message_delta_event.usage.output_tokens = 25

    # Build the async context manager mock for stream
    async def fake_events():
        for evt in [message_start_event, delta_event, message_delta_event]:
            yield evt

    stream_cm = AsyncMock()
    stream_cm.__aenter__ = AsyncMock(return_value=fake_events())
    stream_cm.__aexit__ = AsyncMock(return_value=False)

    client = AsyncMock()
    client.messages.stream = MagicMock(return_value=stream_cm)

    provider = AnthropicProvider(client=client)
    chunks = []
    async for chunk in provider.generate_stream(
        model="claude-sonnet-4-20250514",
        system_prompt=None,
        user_prompt="Hello",
    ):
        chunks.append(chunk)

    assert len(chunks) == 2  # 1 content chunk (from content_block_delta) + done sentinel
    assert chunks[-1].done is True
    # Content chunk
    content_chunks = [c for c in chunks if c.content]
    assert len(content_chunks) == 1
    assert content_chunks[0].content == "Hello world"


@pytest.mark.asyncio
async def test_google_generate_stream_success(mock_google_response):
    """GoogleProvider.generate_stream yields chunks."""
    from assay.providers.google import GoogleProvider

    chunk1 = MagicMock()
    chunk1.text = "Hello"
    chunk1.usage_metadata = None

    chunk2 = MagicMock()
    chunk2.text = " world"
    chunk2.usage_metadata = MagicMock()
    chunk2.usage_metadata.prompt_token_count = 50
    chunk2.usage_metadata.candidates_token_count = 20

    # Real shape: a coroutine function whose result is an async iterator.
    async def chunks_iter():
        for c in [chunk1, chunk2]:
            yield c

    async def fake_stream(*args, **kwargs):
        return chunks_iter()

    client = MagicMock()
    client.aio.models.generate_content_stream = fake_stream

    provider = GoogleProvider(client=client)
    chunks = []
    async for chunk in provider.generate_stream(
        model="gemini-2.0-flash",
        system_prompt=None,
        user_prompt="Hello",
    ):
        chunks.append(chunk)

    # 2 content chunks + 1 done sentinel
    assert len(chunks) == 3
    assert chunks[-1].done is True
    assert chunks[0].content == "Hello"
    assert chunks[1].content == " world"


@pytest.mark.asyncio
async def test_anthropic_generate_stream_rate_limit_error():
    """AnthropicProvider.generate_stream raises ProviderError on rate limit."""
    from assay.providers.anthropic import AnthropicProvider
    import anthropic

    stream_cm = AsyncMock()
    stream_cm.__aenter__ = AsyncMock(
        side_effect=anthropic.RateLimitError(
            message="Rate limit", response=MagicMock(status_code=429), body=None
        )
    )
    stream_cm.__aexit__ = AsyncMock(return_value=False)

    client = AsyncMock()
    client.messages.stream = MagicMock(return_value=stream_cm)

    provider = AnthropicProvider(client=client)
    with pytest.raises(ProviderError) as exc_info:
        async for _ in provider.generate_stream(
            model="claude-sonnet-4-20250514",
            system_prompt=None,
            user_prompt="test",
        ):
            pass

    assert exc_info.value.provider == "anthropic"
    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_google_generate_stream_server_error():
    """GoogleProvider.generate_stream raises ProviderError on server error."""
    from assay.providers.google import GoogleProvider
    from google.genai import errors as genai_errors

    # Real shape: the coroutine raises before returning an iterator.
    async def failing_stream(*args, **kwargs):
        raise genai_errors.ServerError(500, {"error": "Internal"})

    client = MagicMock()
    client.aio.models.generate_content_stream = failing_stream

    provider = GoogleProvider(client=client)
    with pytest.raises(ProviderError) as exc_info:
        async for _ in provider.generate_stream(
            model="gemini-2.0-flash",
            system_prompt=None,
            user_prompt="test",
        ):
            pass

    assert exc_info.value.provider == "google"
    assert exc_info.value.retryable is True


def test_google_stream_double_matches_real_sdk_shape():
    """Contract: the SDK's generate_content_stream is a coroutine function.

    The adapter awaits it before iterating, and the doubles above are written
    in that shape. This test checks the belief against the installed SDK
    itself, so a double written from a wrong belief cannot pass unnoticed.
    """
    import inspect

    from google.genai.models import AsyncModels

    assert inspect.iscoroutinefunction(AsyncModels.generate_content_stream)
