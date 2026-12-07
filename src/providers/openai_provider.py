"""Adaptador de OpenAI (Chat Completions + function calling forzado)."""
from __future__ import annotations

import json
import os
import time

from src.config import MAX_TOKENS, REQUEST_TIMEOUT_S, TEMPERATURE
from src.errors import ConfigError, ProviderError
from src.providers.base import LLMProvider, LLMResponse, TransientProviderError, retry_after_seconds


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, model: str):
        super().__init__(model)
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ConfigError("Falta OPENAI_API_KEY (ver .env.example)")
        import openai

        self._openai = openai
        # max_retries=0: los reintentos los manejamos nosotros, de forma explícita y medible.
        self.client = openai.OpenAI(api_key=api_key, timeout=REQUEST_TIMEOUT_S, max_retries=0)

    def _call_tool(self, system, user, tool_name, tool_description, tool_schema) -> LLMResponse:
        oa = self._openai
        start = time.perf_counter()
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                temperature=TEMPERATURE,
                max_tokens=MAX_TOKENS,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                tools=[{
                    "type": "function",
                    "function": {"name": tool_name, "description": tool_description, "parameters": tool_schema},
                }],
                tool_choice={"type": "function", "function": {"name": tool_name}},
            )
        except oa.RateLimitError as e:
            raise TransientProviderError(f"rate limit: {e}", retry_after_seconds(e)) from e
        except (oa.APITimeoutError, oa.APIConnectionError, oa.InternalServerError) as e:
            raise TransientProviderError(f"error transitorio: {e}") from e
        except oa.AuthenticationError as e:
            raise ProviderError("OPENAI_API_KEY inválida") from e
        except oa.APIStatusError as e:
            raise ProviderError(f"OpenAI devolvió {e.status_code}: {e.message}") from e
        latency = time.perf_counter() - start

        msg = resp.choices[0].message
        raw = ""
        args = None
        if msg.tool_calls:
            raw = msg.tool_calls[0].function.arguments or ""
            try:
                args = json.loads(raw)  # OpenAI devuelve los argumentos como string
            except json.JSONDecodeError:
                args = None  # ej. JSON truncado por max_tokens
        else:
            raw = msg.content or ""

        usage = resp.usage
        return LLMResponse(
            provider=self.name,
            model=self.model,
            args=args,
            raw=raw,
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
            latency_s=round(latency, 3),
            extra={"finish_reason": resp.choices[0].finish_reason, "response_id": resp.id},
        )

