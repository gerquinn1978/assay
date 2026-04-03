from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

import google.generativeai as genai
from google.api_core import exceptions as google_exceptions

from assay.errors import ProviderError
from assay.providers.base import GenerateResult, StreamChunk

if TYPE_CHECKING:
    pass


class GoogleProvider:
    def __init__(self, model: genai.GenerativeModel | None = None):
        self._model = model

    def _get_model(self, model: str, system_prompt: str | None) -> genai.GenerativeModel:
        if self._model is not None:
            return self._model
        kwargs: dict[str, Any] = {"model_name": model}
        if system_prompt is not None:
            kwargs["system_instruction"] = system_prompt
        return genai.GenerativeModel(**kwargs)

    async def generate(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> GenerateResult:
        gmodel = self._get_model(model, system_prompt)

        try:
            response = await gmodel.generate_content_async(user_prompt)
        except google_exceptions.GoogleAPICallError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e
        except google_exceptions.GoogleAPIError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e

        return GenerateResult(
            content=response.text,
            input_tokens=response.usage_metadata.prompt_token_count,
            output_tokens=response.usage_metadata.candidates_token_count,
            model=model,
            provider="google",
        )

    async def generate_stream(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> AsyncIterator[StreamChunk]:
        gmodel = self._get_model(model, system_prompt)

        try:
            response = await gmodel.generate_content_async(user_prompt, stream=True)
        except google_exceptions.GoogleAPICallError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e
        except google_exceptions.GoogleAPIError as e:
            raise ProviderError(str(e), provider="google", retryable=True) from e

        input_tokens = 0
        output_tokens = 0

        async for chunk in response:
            if chunk.text:
                yield StreamChunk(
                    content=chunk.text,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    done=False,
                )
            if chunk.usage_metadata:
                input_tokens = chunk.usage_metadata.prompt_token_count
                output_tokens = chunk.usage_metadata.candidates_token_count

        yield StreamChunk(
            content="",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            done=True,
        )
