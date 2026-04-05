"""Provider factory — creates provider instances from config (C5).

Replaces the hardcoded if/elif dispatch in cli.py with a
registration-based factory.
"""

from __future__ import annotations

import os
from typing import Any

from assay.errors import ConfigError
from assay.providers.base import LLMProvider

_PROVIDER_ENV_VARS: dict[str, str] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "google": "GOOGLE_API_KEY",
}


def _check_api_key(provider: str) -> None:
    env_var = _PROVIDER_ENV_VARS.get(provider)
    if env_var and not os.environ.get(env_var):
        raise ConfigError(
            f"Missing {env_var} environment variable for provider '{provider}'. "
            f"Set it in your .env file or shell environment."
        )


def _create_anthropic(timeout: float) -> Any:
    from assay.providers.anthropic import AnthropicProvider

    return AnthropicProvider(timeout=timeout)


def _create_openai(timeout: float) -> Any:
    from assay.providers.openai import OpenAIProvider

    return OpenAIProvider(timeout=timeout)


def _create_google(timeout: float) -> Any:
    from assay.providers.google import GoogleProvider

    return GoogleProvider(timeout=timeout)


_REGISTRY: dict[str, Any] = {
    "anthropic": _create_anthropic,
    "openai": _create_openai,
    "google": _create_google,
}

VALID_PROVIDERS: frozenset[str] = frozenset(_REGISTRY.keys())


def create_providers(
    needed: set[str] | frozenset[str],
    timeout: float = 120.0,
) -> dict[str, LLMProvider]:
    """Create provider instances for the given provider names.

    Raises KeyError for unknown provider names.
    """
    providers: dict[str, LLMProvider] = {}
    for name in needed:
        if name not in _REGISTRY:
            raise KeyError(f"Unknown provider: {name!r}. Known: {sorted(_REGISTRY.keys())}")
        _check_api_key(name)
        providers[name] = _REGISTRY[name](timeout=timeout)
    return providers
