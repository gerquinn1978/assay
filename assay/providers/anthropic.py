from collections.abc import AsyncIterator

import anthropic

from assay.errors import ProviderError
from assay.providers.base import GenerateResult, StreamChunk


class AnthropicProvider:
    def __init__(self, client: anthropic.AsyncAnthropic | None = None):
        self._client = client or anthropic.AsyncAnthropic()

    async def generate(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> GenerateResult:
        kwargs: dict = {
            "model": model,
            "max_tokens": 4096,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        if system_prompt is not None:
            kwargs["system"] = system_prompt

        try:
            response = await self._client.messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise ProviderError(str(e), provider="anthropic", retryable=False) from e
        except anthropic.RateLimitError as e:
            raise ProviderError(str(e), provider="anthropic", retryable=True) from e
        except anthropic.APIStatusError as e:
            raise ProviderError(str(e), provider="anthropic", retryable=True) from e
        except anthropic.APIConnectionError as e:
            raise ProviderError(str(e), provider="anthropic", retryable=True) from e

        return GenerateResult(
            content=response.content[0].text,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            model=response.model,
            provider="anthropic",
        )

    async def generate_stream(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> AsyncIterator[StreamChunk]:
        kwargs: dict = {
            "model": model,
            "max_tokens": 4096,
            "messages": [{"role": "user", "content": user_prompt}],
            "stream": True,
        }
        if system_prompt is not None:
            kwargs["system"] = system_prompt

        try:
            stream = await self._client.messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise ProviderError(str(e), provider="anthropic", retryable=False) from e
        except anthropic.RateLimitError as e:
            raise ProviderError(str(e), provider="anthropic", retryable=True) from e
        except anthropic.APIStatusError as e:
            raise ProviderError(str(e), provider="anthropic", retryable=True) from e
        except anthropic.APIConnectionError as e:
            raise ProviderError(str(e), provider="anthropic", retryable=True) from e

        input_tokens = 0
        output_tokens = 0

        async with stream as s:
            async for event in s:
                if event.type == "message_start":
                    input_tokens = event.message.usage.input_tokens
                elif event.type == "content_block_delta":
                    yield StreamChunk(
                        content=event.delta.text,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        done=False,
                    )
                elif event.type == "message_delta":
                    output_tokens = event.usage.output_tokens

        yield StreamChunk(
            content="",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            done=True,
        )
