"""Abstracción mínima de proveedor LLM.

El resto del sistema solo conoce `LLMProvider.ask_tool()` y `LLMResponse`; las diferencias
entre OpenAI y Anthropic (formato de la llamada, argumentos como string vs dict, nombres
de los campos de uso de tokens) quedan encapsuladas en cada adaptador.
"""
from __future__ import annotations

import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from src.config import MAX_API_RETRIES, PRICING_USD_PER_MTOK


@dataclass
class LLMResponse:
    provider: str
    model: str
    args: dict | None  # argumentos de la tool ya parseados (None si no se pudieron parsear)
    raw: str  # texto crudo devuelto, útil para informar el error en el reintento
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    api_retries: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def price(self) -> dict[str, float]:
        return PRICING_USD_PER_MTOK.get(self.model, {"input": 0.0, "output": 0.0})

    @property
    def cost_usd(self) -> float:
        """costo = in_tokens * precio_in / 1M + out_tokens * precio_out / 1M"""
        p = self.price
        return round(
            self.input_tokens * p["input"] / 1_000_000 + self.output_tokens * p["output"] / 1_000_000,
            8,
        )


class TransientProviderError(Exception):
    """Error que vale la pena reintentar (rate limit, timeout, 5xx)."""

    def __init__(self, message: str, retry_after_s: float | None = None):
        super().__init__(message)
        self.retry_after_s = retry_after_s


def retry_after_seconds(error) -> float | None:
    """Lee el header Retry-After de un error HTTP del SDK, si existe."""
    try:
        value = error.response.headers.get("retry-after")
        return float(value) if value else None
    except Exception:
        return None


def inline_refs(schema: dict) -> dict:
    """Resuelve los $ref/$defs que genera Pydantic para que el schema sea plano.

    Algunos proveedores aceptan $defs y otros no tanto; un schema plano funciona en ambos.
    """
    defs = schema.get("$defs", {})

    def resolve(node):
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return resolve(defs[name])
            return {k: resolve(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [resolve(x) for x in node]
        return node

    return resolve(schema)


class LLMProvider(ABC):
    name: str = "base"

    def __init__(self, model: str):
        self.model = model

    @abstractmethod
    def _call_tool(self, system: str, user: str, tool_name: str, tool_description: str,
                   tool_schema: dict) -> LLMResponse:
        """Hace UNA llamada forzando la tool. Debe levantar TransientProviderError si es reintentable."""

    def ask_tool(self, system: str, user: str, tool_name: str, tool_description: str,
                 tool_schema: dict) -> LLMResponse:
        """Llama al modelo con reintentos ante errores transitorios (backoff exponencial + jitter,
        respetando Retry-After cuando el proveedor lo informa)."""
        from src.errors import ProviderError

        schema = inline_refs(tool_schema)
        last_error: Exception | None = None
        for attempt in range(MAX_API_RETRIES + 1):
            try:
                resp = self._call_tool(system, user, tool_name, tool_description, schema)
                resp.api_retries = attempt
                return resp
            except TransientProviderError as e:
                last_error = e
                if attempt == MAX_API_RETRIES:
                    break
                wait = e.retry_after_s if e.retry_after_s else min(2 ** attempt, 20)
                time.sleep(wait + random.uniform(0, 0.5))
        raise ProviderError(f"{self.name}: falló tras {MAX_API_RETRIES} reintentos: {last_error}")
