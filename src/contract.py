"""Contrato de salida del servicio: {answer, confidence, category, actions}.

Las categorías y acciones válidas se derivan de config.py (única fuente de verdad),
así que el schema de Pydantic y el JSON Schema que se le pasa al modelo nunca se
desincronizan.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.config import ACTIONS, CATEGORIES

Category = Literal.__getitem__(tuple(CATEGORIES))  # Literal["billing", "technical", ...]
Action = Enum("Action", {name.upper(): name for name in ACTIONS}, type=str)


class TriageResponse(BaseModel):
    """Respuesta estructurada para el agente humano de soporte."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    answer: str = Field(
        min_length=1,
        max_length=1200,
        description="Respuesta sugerida para el cliente, en español, clara y cordial.",
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Confianza en la clasificación, entre 0 y 1.",
    )
    category: Category = Field(description=f"Una de: {', '.join(CATEGORIES)}.")
    actions: list[Action] = Field(
        min_length=1,
        max_length=4,
        description="Acciones sugeridas para el agente humano (1 a 4).",
    )

    @field_validator("answer")
    @classmethod
    def answer_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("answer no puede estar vacío")
        return v.strip()

    @field_validator("actions")
    @classmethod
    def no_duplicate_actions(cls, v: list) -> list:
        if len(set(v)) != len(v):
            raise ValueError("actions no puede tener acciones repetidas")
        return v


TOOL_NAME = "submit_triage"
TOOL_DESCRIPTION = "Registra la clasificación y la respuesta sugerida para un ticket de soporte."
TOOL_SCHEMA: dict = TriageResponse.model_json_schema()
