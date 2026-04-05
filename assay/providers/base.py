from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class GenerateResult:
    content: str
    input_tokens: int
    output_tokens: int
    model: str
    provider: str


@dataclass(frozen=True)
class StreamChunk:
    content: str
    input_tokens: int
    output_tokens: int
    done: bool


@runtime_checkable
class LLMProvider(Protocol):
    async def generate(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> GenerateResult: ...

    # async def with AsyncIterator return: signals to callers that `async for`
    # is the correct consumption pattern. Concrete implementations are async
    # generators (async def with yield), which satisfy AsyncIterator structurally.
    async def generate_stream(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> AsyncIterator[StreamChunk]: ...
