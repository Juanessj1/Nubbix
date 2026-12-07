"""CLI de triage de Nubbix.

Uso:
  python -m src.main "me cobraron dos veces la suscripción"
  python -m src.main "..." --provider anthropic --prompt v1_zero_shot
  python -m src.main --stats          # resumen de data/metrics.jsonl

Salida: JSON validado {answer, confidence, category, actions} por stdout.
Códigos de salida: 0 ok | 2 consulta inválida | 3 contrato inválido | 4 error de proveedor/config.
"""
from __future__ import annotations

import argparse
import json
import sys

from src.config import DEFAULT_PROMPT_VERSION, DEFAULT_PROVIDER
from src.errors import ConfigError, ContractError, InvalidQueryError, ProviderError
from src.metrics import summarize
from src.prompts import list_versions


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Triage de tickets de soporte de Nubbix con LLMs.")
    p.add_argument("query", nargs="?", help="Consulta del cliente en texto libre (o '-' para leer de stdin).")
    p.add_argument("--provider", default=DEFAULT_PROVIDER, choices=["openai", "anthropic", "mock"])
    p.add_argument("--model", default=None, help="Sobrescribe el modelo por defecto del proveedor.")
    p.add_argument("--prompt", default=DEFAULT_PROMPT_VERSION, choices=list_versions())
    p.add_argument("--no-cache", action="store_true", help="No usar la caché MD5.")
    p.add_argument("--verbose", "-v", action="store_true", help="Muestra métricas del request por stderr.")
    p.add_argument("--stats", action="store_true", help="Resumen de data/metrics.jsonl.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.stats:
        print(json.dumps(summarize(), ensure_ascii=False, indent=2))
        return 0

    query = sys.stdin.read() if args.query == "-" else args.query
    if query is None:
        build_parser().print_usage(sys.stderr)
        return 2

    from src.providers import get_provider
    from src.triage import triage

    try:
        result = triage(
            query,
            provider=get_provider(args.provider, args.model),
            prompt_version=args.prompt,
            use_cache=not args.no_cache,
        )
    except InvalidQueryError as e:
        _error("invalid_query", str(e))
        return 2
    except ContractError as e:
        _error("contract_error", str(e))
        return 3
    except (ProviderError, ConfigError) as e:
        _error("provider_error", str(e))
        return 4

    print(json.dumps(result.response.model_dump(), ensure_ascii=False, indent=2))
    if args.verbose:
        print(json.dumps(result.metrics, ensure_ascii=False), file=sys.stderr)
    return 0


def _error(kind: str, message: str) -> None:
    print(json.dumps({"error": kind, "detail": message}, ensure_ascii=False), file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
