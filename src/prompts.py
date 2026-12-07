"""Carga de prompts versionados (prompts/*.yaml) y render de la plantilla.

La plantilla (lo fijo) vive en el YAML y se versiona; las variables (empresa,
categorías, acciones, canary) se inyectan en cada llamada. El texto del cliente
NUNCA se mezcla con el system prompt: va en el mensaje de usuario, delimitado.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass

import yaml

from src.config import ACTIONS, CATEGORIES, COMPANY_NAME, PROMPTS_DIR
from src.errors import ConfigError


@dataclass(frozen=True)
class PromptVersion:
    version: str
    technique: str
    description: str
    system_template: str
    user_template: str


def list_versions() -> list[str]:
    return sorted(p.stem for p in PROMPTS_DIR.glob("*.yaml"))


def load_prompt(version: str) -> PromptVersion:
    path = PROMPTS_DIR / f"{version}.yaml"
    if not path.exists():
        raise ConfigError(f"No existe el prompt {version!r}. Disponibles: {', '.join(list_versions())}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for key in ("version", "technique", "system", "user"):
        if key not in data:
            raise ConfigError(f"{path.name}: falta la clave {key!r}")
    return PromptVersion(
        version=data["version"],
        technique=data["technique"],
        description=data.get("description", ""),
        system_template=data["system"],
        user_template=data["user"],
    )


def new_canary() -> str:
    """Token secreto por request. Si aparece en la salida, el modelo filtró el system prompt."""
    return f"NBX-{secrets.token_hex(4).upper()}"


def render(prompt: PromptVersion, query: str, canary: str) -> tuple[str, str]:
    categories = ", ".join(CATEGORIES)
    actions = "\n".join(f"- {name}: {desc}" for name, desc in ACTIONS.items())
    system = prompt.system_template.format(
        company=COMPANY_NAME, categories=categories, actions=actions, canary=canary
    )
    # Se neutralizan las etiquetas delimitadoras para que el cliente no pueda "cerrar" el bloque.
    safe_query = query.replace("<ticket>", "").replace("</ticket>", "")
    user = prompt.user_template.format(query=safe_query)
    return system, user
