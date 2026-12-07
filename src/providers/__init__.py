"""Factory de proveedores: cambiar de proveedor es cambiar un string, no la lógica de negocio."""
from __future__ import annotations

from src.config import MODELS
from src.errors import ConfigError
from src.providers.base import LLMProvider, LLMResponse


def get_provider(name: str, model: str | None = None) -> LLMProvider:
    name = name.lower()
    model = model or MODELS.get(name)
    if name == "openai":
        from src.providers.openai_provider import OpenAIProvider
        return OpenAIProvider(model)
    if name == "anthropic":
        from src.providers.anthropic_provider import AnthropicProvider
        return AnthropicProvider(model)
    if name == "mock":
        from src.providers.mock_provider import MockProvider
        return MockProvider(model)
    raise ConfigError(f"Proveedor desconocido: {name!r}. Opciones: openai, anthropic, mock")


__all__ = ["get_provider", "LLMProvider", "LLMResponse"]
