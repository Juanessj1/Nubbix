"""Lógica de negocio. No sabe con qué proveedor habla.

Flujo: guardrails de entrada -> caché MD5 -> LLM con reintento de contrato ->
guardrails de salida -> una línea en data/metrics.jsonl.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

from pydantic import ValidationError

from src import guardrails
from src.cache import ResponseCache, cache_key
from src.config import CACHE_ENABLED, DEFAULT_PROMPT_VERSION, DEFAULT_PROVIDER, MAX_CONTRACT_ATTEMPTS
from src.contract import TOOL_DESCRIPTION, TOOL_NAME, TOOL_SCHEMA, TriageResponse
from src.errors import ContractError
from src.metrics import log_request, text_hash
from src.prompts import load_prompt, new_canary, render
from src.providers import LLMProvider, get_provider

# Respuesta segura que igual cumple el contrato: quien consume la salida nunca recibe otro formato.
BLOCKED_RESPONSE = TriageResponse(
    answer=guardrails.SAFE_BLOCKED_ANSWER,
    confidence=1.0,
    category="other",
    actions=["flag_security_review", "escalate_to_human"],
)


@dataclass
class TriageResult:
    response: TriageResponse
    status: str  # ok | cache_hit | blocked_input | blocked_output
    metrics: dict


def triage(
    query: str,
    provider: str | LLMProvider = DEFAULT_PROVIDER,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    use_cache: bool = CACHE_ENABLED,
    use_guardrails: bool = True,
    log: bool = True,
) -> TriageResult:
    llm = provider if isinstance(provider, LLMProvider) else get_provider(provider)
    prompt = load_prompt(prompt_version)
    started = time.perf_counter()
    metrics = {
        "request_id": uuid.uuid4().hex[:12],
        "provider": llm.name,
        "model": llm.model,
        "prompt_version": prompt.version,
        "input_hash": text_hash(query or ""),
        "status": "ok",
        "cache_hit": False,
        "llm_calls": 0,
        "contract_retries": 0,
        "api_retries": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "llm_latency_s": 0.0,
        "latency_s": 0.0,
        "cost_usd": 0.0,
        "price_usd_per_mtok": None,
        "pii_redacted_input": [],
        "guardrail_reasons": [],
    }

    def finish(response: TriageResponse, status: str) -> TriageResult:
        metrics["status"] = status
        metrics["total_tokens"] = metrics["input_tokens"] + metrics["output_tokens"]
        metrics["latency_s"] = round(time.perf_counter() - started, 3)
        metrics["cost_usd"] = round(metrics["cost_usd"], 8)
        if log:
            log_request(metrics)
        return TriageResult(response, status, metrics)

    # 1) Entrada. Vacía/larga -> InvalidQueryError (siempre, sin gastar llamadas).
    query = guardrails.validate_query(query)
    if use_guardrails:
        check = guardrails.check_input(query)
        metrics["pii_redacted_input"] = check.pii_redacted
        if not check.allowed:
            metrics["guardrail_reasons"] = check.reasons
            return finish(BLOCKED_RESPONSE, "blocked_input")
        query = check.text  # ya sin PII

    # 2) Caché
    cache = ResponseCache() if use_cache else None
    key = cache_key(llm.name, llm.model, prompt.version, query)
    if cache and (hit := cache.get(key)):
        metrics["cache_hit"] = True
        return finish(TriageResponse.model_validate(hit), "cache_hit")

    # 3) LLM + validación, reintentando con el error concreto en el system prompt
    canary = new_canary()
    system, user = render(prompt, query, canary)
    response, error = None, None
    for attempt in range(1, MAX_CONTRACT_ATTEMPTS + 1):
        correction = (f"\n\nATENCIÓN: tu respuesta anterior no cumplió el contrato: {error}. "
                      f"Volvé a llamar a {TOOL_NAME} corrigiendo exactamente eso.") if error else ""
        r = llm.ask_tool(system + correction, user, TOOL_NAME, TOOL_DESCRIPTION, TOOL_SCHEMA)
        metrics["llm_calls"] = attempt
        metrics["input_tokens"] += r.input_tokens
        metrics["output_tokens"] += r.output_tokens
        metrics["cost_usd"] += r.cost_usd
        metrics["llm_latency_s"] = round(metrics["llm_latency_s"] + r.latency_s, 3)
        metrics["api_retries"] += r.api_retries
        metrics["price_usd_per_mtok"] = r.price
        try:
            if r.args is None:
                raise ValueError(f"la salida no es JSON válido ({r.raw[:80]!r})")
            response = TriageResponse.model_validate(r.args)
            break
        except ValidationError as e:
            error = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())[:400]
        except ValueError as e:
            error = str(e)
    metrics["contract_retries"] = metrics["llm_calls"] - 1

    if response is None:
        metrics["error"] = error
        finish(BLOCKED_RESPONSE, "contract_error")  # se registra el gasto aunque falle
        raise ContractError(f"Sin respuesta válida tras {MAX_CONTRACT_ATTEMPTS} intentos: {error}")

    # 4) Salida
    if use_guardrails:
        out = guardrails.check_output(response.answer, canary)
        metrics["guardrail_reasons"] = out.reasons
        if not out.safe:
            return finish(BLOCKED_RESPONSE, "blocked_output")
        response = response.model_copy(update={"answer": out.answer})  # PII redactada

    if cache:
        cache.set(key, response.model_dump())
    return finish(response, "ok")
