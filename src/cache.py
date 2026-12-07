"""Extra credit: caché de respuestas con hash MD5.

Clave = MD5(proveedor | modelo | versión de prompt | consulta normalizada). Si un cliente
manda la misma consulta, se devuelve la respuesta ya validada sin volver a pagar tokens.
MD5 se usa como hash de indexación (rápido y suficiente), no como mecanismo de seguridad.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.config import CACHE_PATH


def cache_key(provider: str, model: str, prompt_version: str, query: str) -> str:
    normalized = " ".join(query.lower().split())
    return hashlib.md5(f"{provider}|{model}|{prompt_version}|{normalized}".encode("utf-8")).hexdigest()


class ResponseCache:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or CACHE_PATH)
        self._data: dict[str, dict] | None = None

    def _load(self) -> dict:
        if self._data is None:
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                self._data = {}
        return self._data

    def get(self, key: str) -> dict | None:
        return self._load().get(key)

    def set(self, key: str, value: dict) -> None:
        data = self._load()
        data[key] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
