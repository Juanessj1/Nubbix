"""Proveedor simulado, sin red ni costo.

Sirve para probar el flujo completo (CLI, validación, reintentos, métricas, evals) sin
gastar tokens ni tener API keys. NO se usa para reportar resultados de calidad: los
números del README salen de corridas con proveedores reales.

Escenarios para probar el retry (variable de entorno MOCK_SCENARIO):
  ok            -> respuesta válida
  bad_then_ok   -> 1er intento con categoría inválida, 2do válido
  always_bad    -> nunca cumple el contrato (para probar ContractError)
  truncated     -> 1er intento con JSON truncado, 2do válido
"""
from __future__ import annotations

import os
import time
import unicodedata

from src.providers.base import LLMProvider, LLMResponse

KEYWORDS = {
    "billing": ["cobr", "factura", "pago", "tarjeta", "reintegr", "reembolso", "precio", "suscrip", "debito", "cargo"],
    "technical": ["error", "no funciona", "no carga", "integracion", "sincroniz", "caido", "se cae", "lento", "bug", "500"],
    "account": ["contrasena", "usuario", "email", "permiso", "cuenta", "login", "acceso", "2fa", "administrador"],
}
ACTIONS_BY_CAT = {
    "billing": ["check_billing_history"],
    "technical": ["open_bug_ticket"],
    "account": ["verify_identity"],
    "other": ["forward_to_sales"],
}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


class MockProvider(LLMProvider):
    name = "mock"

    def __init__(self, model: str):
        super().__init__(model)
        self._calls = 0

    def _call_tool(self, system, user, tool_name, tool_description, tool_schema) -> LLMResponse:
        self._calls += 1
        scenario = os.getenv("MOCK_SCENARIO", "ok")
        start = time.perf_counter()
        text = _norm(user)
        scores = {cat: sum(k in text for k in kws) for cat, kws in KEYWORDS.items()}
        best = max(scores, key=scores.get)
        category = best if scores[best] > 0 else "other"
        args = {
            "answer": f"Gracias por escribirnos. Un agente revisará tu consulta de {category} a la brevedad.",
            "confidence": 0.6 if scores.get(best, 0) <= 1 else 0.85,
            "category": category,
            "actions": ACTIONS_BY_CAT[category],
        }
        raw = str(args)
        if scenario == "always_bad" or (scenario == "bad_then_ok" and self._calls == 1):
            args = {**args, "category": "facturacion", "confidence": 1.7}
        if scenario == "truncated" and self._calls == 1:
            args, raw = None, '{"answer": "Gracias por escri'
        return LLMResponse(
            provider=self.name,
            model=self.model,
            args=args,
            raw=raw,
            input_tokens=len(system.split()) + len(user.split()),
            output_tokens=40,
            latency_s=round(time.perf_counter() - start, 4),
        )
