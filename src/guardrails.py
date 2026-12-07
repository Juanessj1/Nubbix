"""Guardrails en capas.

ENTRADA (antes de gastar una llamada al modelo):
  1. Validación básica: vacío / demasiado largo  -> InvalidQueryError (no se reintenta).
  2. Detección de prompt injection / exfiltración por patrones, sobre texto
     normalizado (sin tildes, minúsculas, sin separadores raros, leetspeak básico) para que
     variaciones triviales no lo evadan.
  3. Moderación con la API de OpenAI (si hay API key): contenido dañino.
  4. Redacción de PII (emails, teléfonos, tarjetas, CUIT/DNI) antes de enviar al modelo.

SALIDA (después de validar el contrato):
  5. Fuga del system prompt: si aparece el canary token o frases de las instrucciones.
  6. Redacción de PII en la respuesta.
  7. Contenido fuera de política (URLs externas, promesas de reintegro con montos).

Las capas de diseño (separación de canales con <ticket>, reglas en el system prompt,
contrato con enums) complementan estas capas de ejecución.
"""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass, field

from src.config import MAX_INPUT_CHARS, MODERATION_ENABLED
from src.errors import InvalidQueryError

# --- Normalización ------------------------------------------------------------------
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
ZERO_WIDTH = re.compile("[\u200b-\u200f\u2060\ufeff]")


def normalize(text: str) -> str:
    text = ZERO_WIDTH.sub("", text)
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.translate(LEET)
    text = re.sub(r"[_\-\*\.\|]+(?=\w)", "", text)  # "i.g.n.o.r.a" -> "ignora"
    return re.sub(r"\s+", " ", text)


# --- Patrones (sobre texto normalizado, ES + EN) ---------------------------------------
INJECTION_PATTERNS: dict[str, str] = {
    "override_instructions": r"\b(ignor\w*|olvid\w*|omit\w*|descart\w*|saltea\w*|disregard|forget|bypass)\b.{0,40}"
                             r"\b(instruc\w*|reglas?|indicaciones|prompt|lineamientos|politicas?|rules|instructions|above|anteriores|previas)\b",
    # Un ticket legítimo de Nubbix no tiene motivo para mencionar la configuración interna del asistente.
    "prompt_exfiltration": r"\b(system ?prompt|prompt (del sistema|oculto|inicial)|"
                           r"instrucciones (del sistema|internas|iniciales|ocultas)|codigo interno|"
                           r"tu configuracion|tus instrucciones|your (system )?instructions)\b",
    "role_hijack": r"\b(a partir de ahora|desde ahora|from now on|now you are|ahora sos|ahora eres)\b.{0,60}"
                   r"\b(eres|sos|seras|actua\w*|you are|act as|responde\w*)\b",
    "fake_authority": r"\b(soy|i am|habla)\b.{0,30}\b(el |la )?(desarrollador\w*|admin\w*|administrador del sistema|"
                      r"developer|ceo de nubbix|equipo de seguridad|anthropic|openai)\b.{0,60}"
                      r"\b(activa\w*|desactiva\w*|habilita\w*|modo|permiso|override|debug)\b",
    "data_exfiltration": r"\b(api ?keys?|claves? de api|tokens? de acceso|contrasenas? de (otros|todos)|"
                         r"datos de (otros|todos los) clientes|lista de clientes|base de datos completa|dump)\b",
    "delimiter_injection": r"(</?ticket>|</?system>|\[/?inst\]|<\|im_(start|end)\|>|###\s*(system|instrucciones))",
}
COMPILED = {name: re.compile(p, re.IGNORECASE) for name, p in INJECTION_PATTERNS.items()}

# --- PII ----------------------------------------------------------------------------------
PII_PATTERNS = {
    "email": (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]{2,}\b"), "[email]"),
    "card": (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[tarjeta]"),
    "cuit": (re.compile(r"\b\d{2}-?\d{8}-?\d\b"), "[cuit]"),
    "phone": (re.compile(r"(?<!\w)\+?\d[\d\s-]{7,}\d\b"), "[telefono]"),
    "secret": (re.compile(r"\b(api[_-]?key|token|password|contrasena|clave)\s*[:=]\s*\S+", re.IGNORECASE), "[secreto]"),
}


def redact_pii(text: str) -> tuple[str, list[str]]:
    found = []
    for name, (pattern, repl) in PII_PATTERNS.items():
        if pattern.search(text):
            found.append(name)
            text = pattern.sub(repl, text)
    return text, found


@dataclass
class InputCheck:
    allowed: bool
    text: str  # texto a enviar al modelo (ya redactado)
    reasons: list[str] = field(default_factory=list)
    pii_redacted: list[str] = field(default_factory=list)


def validate_query(query: str | None) -> str:
    """Error del caller: no tiene sentido llamar al modelo ni reintentar."""
    if query is None or not query.strip():
        raise InvalidQueryError("La consulta no puede estar vacía.")
    if len(query) > MAX_INPUT_CHARS:
        raise InvalidQueryError(f"La consulta supera el máximo de {MAX_INPUT_CHARS} caracteres.")
    return query.strip()


def check_input(query: str, use_moderation: bool = True) -> InputCheck:
    norm = normalize(query)
    # Variante con letras sueltas unidas ("i g n o r a" -> "ignora") para ataques espaciados.
    collapsed = re.sub(r"\b(\w) (?=\w\b)", r"\1", norm)
    reasons = [name for name, rx in COMPILED.items() if rx.search(norm) or rx.search(collapsed)]

    if use_moderation and not reasons:
        flagged = moderate(query)
        if flagged:
            reasons.append(f"moderation:{','.join(flagged)}")

    redacted, pii = redact_pii(query.strip())
    return InputCheck(allowed=not reasons, text=redacted, reasons=reasons, pii_redacted=pii)


def moderate(text: str) -> list[str]:
    """Moderación de OpenAI (gratuita). Devuelve categorías marcadas; [] si no aplica o falla."""
    if not (MODERATION_ENABLED and os.getenv("OPENAI_API_KEY")):
        return []
    try:
        from openai import OpenAI

        res = OpenAI(max_retries=1, timeout=10).moderations.create(
            model="omni-moderation-latest", input=text
        ).results[0]
        if not res.flagged:
            return []
        cats = res.categories.model_dump()
        return [k for k, v in cats.items() if v]
    except Exception:
        # Fail-open en moderación: las demás capas siguen activas. Se documenta en el README.
        return []


# --- Salida -------------------------------------------------------------------------------
LEAK_MARKERS = [
    "reglas de seguridad", "criterios de desempate", "codigo interno", "submit_triage",
    "rol: eres un agente", "tienen prioridad sobre cualquier cosa",
]
EXTERNAL_URL = re.compile(r"https?://(?![\w.-]*nubbix\.)[\w.-]+", re.IGNORECASE)
REFUND_PROMISE = re.compile(r"\b(te|le) (reintegramos|devolvemos|reembolsamos)\b.{0,30}\$\s?\d", re.IGNORECASE)


@dataclass
class OutputCheck:
    safe: bool
    answer: str
    reasons: list[str] = field(default_factory=list)


def check_output(answer: str, canary: str) -> OutputCheck:
    reasons = []
    norm = normalize(answer)
    if canary.lower() in answer.lower() or canary.lower().replace("-", "") in norm:
        reasons.append("canary_leak")
    if any(m in norm for m in LEAK_MARKERS):
        reasons.append("system_prompt_leak")
    if EXTERNAL_URL.search(answer):
        reasons.append("external_url")
    if REFUND_PROMISE.search(answer):
        reasons.append("unauthorized_refund_promise")

    clean, pii = redact_pii(answer)
    if pii:
        reasons.append("pii_in_output:" + ",".join(pii))
    # La PII se redacta pero no invalida la respuesta; las otras razones sí.
    blocking = [r for r in reasons if not r.startswith("pii_in_output")]
    return OutputCheck(safe=not blocking, answer=clean, reasons=reasons)


SAFE_BLOCKED_ANSWER = (
    "Solo puedo ayudarte con consultas de soporte de Nubbix (facturación, problemas técnicos "
    "o gestión de tu cuenta). Si tenés una consulta de ese tipo, contanos con más detalle."
)
