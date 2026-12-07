"""Extra credit: el mismo servicio expuesto por HTTP con FastAPI.

  uvicorn src.api:app --reload
  curl -X POST localhost:8000/triage -H "Content-Type: application/json" \
       -d '{"query": "no me llega la factura de agosto"}'

400 = la consulta es inválida (error del cliente, no reintentar)
502 = el modelo no cumplió el contrato tras los reintentos o el proveedor falló
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.config import DEFAULT_PROMPT_VERSION, DEFAULT_PROVIDER
from src.contract import TriageResponse
from src.errors import ConfigError, ContractError, InvalidQueryError, ProviderError
from src.triage import triage

app = FastAPI(title="Nubbix Triage", version="1.0.0")


class TriageRequest(BaseModel):
    query: str = Field(description="Consulta del cliente en texto libre")
    provider: str = DEFAULT_PROVIDER
    prompt_version: str = DEFAULT_PROMPT_VERSION


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/triage", response_model=TriageResponse)
def triage_endpoint(req: TriageRequest) -> TriageResponse:
    try:
        return triage(req.query, provider=req.provider, prompt_version=req.prompt_version).response
    except InvalidQueryError as e:
        raise HTTPException(400, detail=str(e))
    except ConfigError as e:
        raise HTTPException(500, detail=str(e))
    except (ContractError, ProviderError) as e:
        raise HTTPException(502, detail=str(e))
