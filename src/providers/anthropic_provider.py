"""Adaptador de Anthropic (Messages API + tool use forzado)."""
from __future__ import annotations

import json
import os
import time

from src.config import MAX_TOKENS, REQUEST_TIMEOUT_S, TEMPERATURE
from src.errors import ConfigError, ProviderError
from src.providers.base import LLMProvider, LLMResponse, TransientProviderError, retry_after_seconds


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, model: str):
        super().__init__(model)
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise ConfigError("Falta ANTHROPIC_API_KEY (ver .env.example)")
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key, timeout=REQUEST_TIMEOUT_S, max_retries=0)
        # Las versiones nuevas del SDK ya no aceptan `temperature` en messages.create;
        # se envía solo si la versión instalada lo soporta (ver README, "Decisiones técnicas").
        import inspect

        self._supports_temperature = "temperature" in inspect.signature(self.client.messages.create).parameters

    def _call_tool(self, system, user, tool_name, tool_description, tool_schema) -> LLMResponse:
        an = self._anthropic
        start = time.perf_counter()
        sampling = {"temperature": TEMPERATURE} if self._supports_temperature else {}
        try:
            resp = self.client.messages.create(
                model=self.model,
                **sampling,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                tools=[{"name": tool_name, "description": tool_description, "input_schema": tool_schema}],
                tool_choice={"type": "tool", "name": tool_name},
            )
        except an.RateLimitError as e:
            raise TransientProviderError(f"rate limit: {e}", retry_after_seconds(e)) from e
        except (an.APITimeoutError, an.APIConnectionError, an.InternalServerError) as e:
            raise TransientProviderError(f"error transitorio: {e}") from e
        except an.AuthenticationError as e:
            raise ProviderError("ANTHROPIC_API_KEY inválida") from e
        except an.APIStatusError as e:
            if e.status_code == 529:  # overloaded
                raise TransientProviderError("Anthropic sobrecargado (529)") from e
            raise ProviderError(f"Anthropic devolvió {e.status_code}: {e.message}") from e
        latency = time.perf_counter() - start

        tool_block = next((b for b in resp.content if b.type == "tool_use"), None)
        if tool_block is not None:
            args = tool_block.input if isinstance(tool_block.input, dict) else None  # ya llega como dict
            raw = json.dumps(tool_block.input, ensure_ascii=False)
        else:
            args = None
            raw = "".join(getattr(b, "text", "") for b in resp.content)

        return LLMResponse(
            provider=self.name,
            model=self.model,
            args=args,
            raw=raw,
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            latency_s=round(latency, 3),
            extra={"stop_reason": resp.stop_reason, "response_id": resp.id},
        )

