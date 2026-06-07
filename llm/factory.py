"""LLM Factory for creating clients."""
from __future__ import annotations

from typing import Optional

from config import Settings
from .client import BaseLLMClient, OpenAIClient, AnthropicClient


class LLMFactory:
    """Factory for creating LLM clients."""

    @staticmethod
    def create(settings: Settings) -> BaseLLMClient:
        """Create LLM client based on settings.

        Args:
            settings: Settings object with LLM configuration

        Returns:
            Configured LLM client

        Raises:
            ValueError: If provider is not supported
        """
        provider = settings.provider.lower()

        if provider == "openai":
            return OpenAIClient(
                api_key=settings.api_key,
                model=settings.model,
                base_url=settings.base_url,
                timeout=settings.timeout,
            )
        elif provider == "anthropic":
            return AnthropicClient(
                api_key=settings.api_key,
                model=settings.model,
                timeout=settings.timeout,
            )
        else:
            raise ValueError(f"Unsupported LLM provider: {provider}")
