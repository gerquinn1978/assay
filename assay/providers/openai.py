from collections.abc import AsyncIterator

import openai

from assay.errors import ProviderError
from assay.providers.base import GenerateResult, StreamChunk


class OpenAIProvider:
    def __init__(self, client: openai.AsyncOpenAI | None = None, timeout: float = 120.0):
        self._client = client or openai.AsyncOpenAI(timeout=timeout)

    async def generate(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> GenerateResult:
        messages: list[dict[str, str]] = []
        if system_prompt is not None:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        try:
            response = await self._client.chat.completions.create(
                model=model,
                messages=messages,
            )
        except openai.AuthenticationError as e:
            raise ProviderError(str(e), provider="openai", retryable=False) from e
        except openai.RateLimitError as e:
            raise ProviderError(str(e), provider="openai", retryable=True) from e
        except openai.APIStatusError as e:
            retryable = e.status_code in (429, 500, 502, 503)
            raise ProviderError(str(e), provider="openai", retryable=retryable) from e
        except openai.APIConnectionError as e:
            raise ProviderError(str(e), provider="openai", retryable=True) from e

        content = response.choices[0].message.content or "" if response.choices else ""
        input_tokens = response.usage.prompt_tokens if response.usage else 0
        output_tokens = response.usage.completion_tokens if response.usage else 0

        return GenerateResult(
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model=response.model,
            provider="openai",
        )

    async def generate_stream(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> AsyncIterator[StreamChunk]:
        messages: list[dict[str, str]] = []
        if system_prompt is not None:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        try:
            stream = await self._client.chat.completions.create(
                model=model,
                messages=messages,
                stream=True,
                stream_options={"include_usage": True},
            )
        except openai.AuthenticationError as e:
            raise ProviderError(str(e), provider="openai", retryable=False) from e
        except openai.RateLimitError as e:
            raise ProviderError(str(e), provider="openai", retryable=True) from e
        except openai.APIStatusError as e:
            retryable = e.status_code in (429, 500, 502, 503)
            raise ProviderError(str(e), provider="openai", retryable=retryable) from e
        except openai.APIConnectionError as e:
            raise ProviderError(str(e), provider="openai", retryable=True) from e

        input_tokens = 0
        output_tokens = 0

        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield StreamChunk(
                    content=chunk.choices[0].delta.content,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    done=False,
                )
            if chunk.usage:
                input_tokens = chunk.usage.prompt_tokens
                output_tokens = chunk.usage.completion_tokens

        yield StreamChunk(
            content="",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            done=True,
        )
