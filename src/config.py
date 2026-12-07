"""Configuración central del servicio.

Única fuente de verdad para categorías, acciones, precios y parámetros de llamada.
Todo lo sensible (API keys) se lee desde variables de entorno (ver .env.example).
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

PROMPTS_DIR = ROOT_DIR / "prompts"
DATA_DIR = ROOT_DIR / "data"
METRICS_PATH = Path(os.getenv("METRICS_PATH", DATA_DIR / "metrics.jsonl"))
CACHE_PATH = Path(os.getenv("CACHE_PATH", DATA_DIR / "cache.json"))

COMPANY_NAME = "Nubbix"

# --- Contrato -----------------------------------------------------------------
# Si se agrega una categoría o acción, se cambia SOLO acá: el schema Pydantic,
# el JSON Schema de la tool y los prompts se derivan de estas listas.
CATEGORIES: list[str] = ["billing", "technical", "account", "other"]

ACTIONS: dict[str, str] = {
    "escalate_to_human": "Derivar a un agente humano de nivel 2",
    "request_more_info": "Pedirle al cliente más datos (ej. capturas, número de factura, email de la cuenta)",
    "check_billing_history": "Revisar el historial de cobros y facturas del cliente",
    "issue_refund_review": "Abrir revisión de reintegro/reembolso",
    "resend_invoice": "Reenviar la factura solicitada",
    "open_bug_ticket": "Abrir ticket técnico para el equipo de ingeniería",
    "check_integration_status": "Revisar el estado de la integración/servicio afectado",
    "send_kb_article": "Enviar artículo de la base de conocimiento",
    "verify_identity": "Verificar identidad del titular antes de cambiar datos de la cuenta",
    "update_account_settings": "Guiar o aplicar el cambio de configuración de la cuenta",
    "forward_to_sales": "Derivar a ventas/comercial",
    "flag_security_review": "Marcar el ticket para revisión de seguridad (posible abuso)",
}

# --- Proveedores --------------------------------------------------------------
DEFAULT_PROVIDER = os.getenv("LLM_PROVIDER", "openai")
DEFAULT_PROMPT_VERSION = os.getenv("PROMPT_VERSION", "v2_few_shot")

MODELS = {
    "openai": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
    "anthropic": os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5"),
    "mock": "mock-keyword-v1",
}

# Parámetros de llamada (justificados en el README, sección "Decisiones técnicas"):
# - temperature baja: es una tarea de clasificación, buscamos consistencia, no creatividad.
# - max_tokens acotado: la respuesta es un JSON corto; evita respuestas largas y caras.
TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.1"))
MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "500"))
REQUEST_TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S", "30"))

# Reintentos
MAX_CONTRACT_ATTEMPTS = int(os.getenv("MAX_CONTRACT_ATTEMPTS", "3"))  # respuesta no válida
MAX_API_RETRIES = int(os.getenv("MAX_API_RETRIES", "4"))  # rate limit / errores transitorios

# --- Precios (USD por 1M de tokens) ------------------------------------------------
# Fuente: páginas oficiales de precios de cada proveedor. Verificar antes de usar:
#   https://openai.com/api/pricing   |   https://www.anthropic.com/pricing
# Se guardan en cada línea de metrics.jsonl para que el costo sea auditable.
PRICING_USD_PER_MTOK: dict[str, dict[str, float]] = {
    "gpt-4.1-mini": {"input": 0.40, "output": 1.60},
    "gpt-4.1-nano": {"input": 0.10, "output": 0.40},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "claude-haiku-4-5": {"input": 1.00, "output": 5.00},
    "claude-sonnet-4-5": {"input": 3.00, "output": 15.00},
    "mock-keyword-v1": {"input": 0.0, "output": 0.0},
}

# --- Guardrails ---------------------------------------------------------------------
MAX_INPUT_CHARS = int(os.getenv("MAX_INPUT_CHARS", "2000"))
# Moderación con la API de OpenAI (gratuita). Se activa solo si hay OPENAI_API_KEY.
MODERATION_ENABLED = os.getenv("MODERATION_ENABLED", "true").lower() == "true"

# --- Caché (extra credit) ---------------------------------------------------------------
CACHE_ENABLED = os.getenv("CACHE_ENABLED", "true").lower() == "true"
