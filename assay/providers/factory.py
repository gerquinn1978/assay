"""Provider factory — creates provider instances from config (C5).

Replaces the hardcoded if/elif dispatch in cli.py with a
registration-based factory.
"""

from __future__ import annotations

from typing import Any

from assay.providers.base import LLMProvider


def _create_anthropic() -> Any:
    from assay.providers.anthropic import AnthropicProvider

    return AnthropicProvider()


def _create_openai() -> Any:
    from assay.providers.openai import OpenAIProvider

    return OpenAIProvider()


def _create_google() -> Any:
    from assay.providers.google import GoogleProvider

    return GoogleProvider()


_REGISTRY: dict[str, Any] = {
    "anthropic": _create_anthropic,
    "openai": _create_openai,
    "google": _create_google,
}


def create_providers(
    needed: set[str],
) -> dict[str, LLMProvider]:
    """Create provider instances for the given provider names.

    Raises KeyError for unknown provider names.
    """
    providers: dict[str, LLMProvider] = {}
    for name in needed:
        if name not in _REGISTRY:
            raise KeyError(f"Unknown provider: {name!r}. Known: {sorted(_REGISTRY.keys())}")
        providers[name] = _REGISTRY[name]()
    return providers
