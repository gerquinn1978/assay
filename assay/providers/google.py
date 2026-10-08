from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
from google import genai
from google.genai import errors as genai_errors, types

from assay.errors import ProviderError
from assay.providers.base import GenerateResult, StreamChunk


class GoogleProvider:
    def __init__(self, client: genai.Client | None = None, timeout: float = 120.0):
        self._client = client or genai.Client(
            http_options=types.HttpOptions(timeout=round(timeout * 1000)),
        )

    async def generate(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> GenerateResult:
        config = types.GenerateContentConfig()
        if system_prompt is not None:
            config.system_instruction = system_prompt

        try:
            response = await self._client.aio.models.generate_content(
                model=model,
                contents=user_prompt,
                config=config,
            )
        except genai_errors.ClientError as e:
            raise ProviderError(str(e), provider="google", retryable=False) from e
        except genai_errors.ServerError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e
        except genai_errors.APIError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e
        except httpx.HTTPError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e
        except (TimeoutError, ConnectionError) as e:
            # google-genai does not normalise transport errors. With the aiohttp
            # transport a timeout surfaces as a bare asyncio.TimeoutError and a
            # dropped connection as a ConnectionError — neither is an httpx
            # error. Treat both as retryable.
            raise ProviderError(str(e), provider="google", retryable=True) from e

        input_tokens = response.usage_metadata.prompt_token_count or 0
        output_tokens = response.usage_metadata.candidates_token_count or 0

        return GenerateResult(
            content=response.text or "",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model=model,
            provider="google",
        )

    async def generate_stream(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> AsyncIterator[StreamChunk]:
        config = types.GenerateContentConfig()
        if system_prompt is not None:
            config.system_instruction = system_prompt

        input_tokens = 0
        output_tokens = 0

        try:
            # generate_content_stream is a coroutine function: await it to get
            # the async iterator, then iterate.
            stream = await self._client.aio.models.generate_content_stream(
                model=model,
                contents=user_prompt,
                config=config,
            )
            async for chunk in stream:
                if chunk.text:
                    yield StreamChunk(
                        content=chunk.text,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        done=False,
                    )
                if chunk.usage_metadata:
                    input_tokens = chunk.usage_metadata.prompt_token_count or 0
                    output_tokens = chunk.usage_metadata.candidates_token_count or 0
        except genai_errors.ClientError as e:
            raise ProviderError(str(e), provider="google", retryable=False) from e
        except genai_errors.ServerError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e
        except genai_errors.APIError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e
        except httpx.HTTPError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e

        yield StreamChunk(
            content="",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            done=True,
        )
