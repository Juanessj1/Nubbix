"""Registro de métricas en data/metrics.jsonl (append-only, una línea por request).

Cada línea guarda los tokens, la latencia, el precio unitario usado y el costo, de modo
que cualquiera pueda recalcular: cost_usd = in*price_in/1e6 + out*price_out/1e6.
El texto del cliente NO se guarda (solo un hash), para no persistir PII en los logs.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from src.config import METRICS_PATH


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def log_request(record: dict, path: Path | None = None) -> dict:
    path = Path(path or METRICS_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = {"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"), **record}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return line


def summarize(path: Path | None = None) -> dict:
    """Resumen rápido del log (usado por `python -m src.main --stats`)."""
    path = Path(path or METRICS_PATH)
    if not path.exists():
        return {"requests": 0}
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    called = [r for r in rows if r.get("llm_calls", 0) > 0]
    by_provider: dict[str, dict] = {}
    for r in called:
        p = by_provider.setdefault(f"{r['provider']}/{r['model']}", {"requests": 0, "cost_usd": 0.0, "latency": []})
        p["requests"] += 1
        p["cost_usd"] += r["cost_usd"]
        p["latency"].append(r["latency_s"])
    for p in by_provider.values():
        lat = sorted(p.pop("latency"))
        p["cost_usd"] = round(p["cost_usd"], 6)
        p["latency_p50_s"] = lat[len(lat) // 2]
        p["latency_p95_s"] = lat[min(len(lat) - 1, int(len(lat) * 0.95))]
    return {
        "requests": len(rows),
        "llm_requests": len(called),
        "cache_hits": sum(1 for r in rows if r.get("cache_hit")),
        "blocked_input": sum(1 for r in rows if r.get("status") == "blocked_input"),
        "total_cost_usd": round(sum(r.get("cost_usd", 0) for r in rows), 6),
        "by_provider": by_provider,
    }
