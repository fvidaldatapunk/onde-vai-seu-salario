import logging
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

import agent

log = logging.getLogger("assistente")

# Endereços (origens) do site que podem chamar o serviço, separados por vírgula.
# Exemplo: https://seu-usuario.github.io   (sem barra no fim e sem o caminho do repositório)
ALLOWED = [o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
LIMIT_IP_MIN = int(os.getenv("LIMIT_IP_MIN", "6"))          # pedidos por minuto, por pessoa
LIMIT_IP_DAY = int(os.getenv("LIMIT_IP_DAY", "20"))         # pedidos por dia, por pessoa
LIMIT_GLOBAL_DAY = int(os.getenv("LIMIT_GLOBAL_DAY", "80")) # pedidos por dia, no total (ajuste ao limite do Groq)

app = FastAPI(title="Assistente financeiro", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED,
    allow_methods=["POST", "GET"],
    allow_headers=["Content-Type"],
    max_age=600,
)


# ---------- limites de uso (em memória; zeram se o servidor reiniciar) ----------
_por_minuto: Dict[str, deque] = defaultdict(deque)
_por_dia: Dict[str, int] = defaultdict(int)
_dia_atual: Optional[str] = None
_total_dia = 0


def _checar_limites(ip: str) -> None:
    global _dia_atual, _total_dia
    agora = time.time()
    hoje = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if hoje != _dia_atual:
        _por_dia.clear()
        _por_minuto.clear()
        _dia_atual, _total_dia = hoje, 0
    fila = _por_minuto[ip]
    while fila and agora - fila[0] > 60:
        fila.popleft()
    if len(fila) >= LIMIT_IP_MIN or _por_dia[ip] >= LIMIT_IP_DAY or _total_dia >= LIMIT_GLOBAL_DAY:
        raise HTTPException(status_code=429, detail="limit")
    fila.append(agora)
    _por_dia[ip] += 1
    _total_dia += 1


# ---------- formato dos dados aceitos (tudo fora disso é recusado) ----------
class Fixa(BaseModel):
    nome: str = Field(max_length=40)
    valor: float


class MesAnterior(BaseModel):
    dia_a_dia_total: float
    segmentos: Dict[str, float] = Field(default_factory=dict)

    @field_validator("segmentos")
    @classmethod
    def _segs(cls, v):
        if len(v) > 20 or any(len(k) > 40 for k in v):
            raise ValueError("segmentos")
        return v


class Resumo(BaseModel):
    idioma: Literal["pt-BR", "es", "en"]
    moeda: Literal["BRL", "EUR", "USD"]
    mes: str = Field(pattern=r"^\d{4}-\d{2}$")
    dia_atual: int = Field(ge=1, le=31)
    dias_no_mes: int = Field(ge=28, le=31)
    salario: float = Field(ge=0, le=1e9)
    fixas_total: float
    fixas: List[Fixa] = Field(default_factory=list, max_length=12)
    dia_a_dia_total: float
    segmentos: Dict[str, float] = Field(default_factory=dict)
    sobra: float
    comprometido_pct: Optional[float] = None
    media_diaria: Optional[float] = None
    sobra_projetada: Optional[float] = None
    mes_anterior: Optional[MesAnterior] = None

    @field_validator("segmentos")
    @classmethod
    def _segs(cls, v):
        if len(v) > 20 or any(len(k) > 40 for k in v):
            raise ValueError("segmentos")
        return v


class Msg(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=1500)


class ChatIn(BaseModel):
    resumo: Resumo
    texto: str = Field(default="", max_length=500)
    historico: List[Msg] = Field(default_factory=list, max_length=8)


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/chat")
def chat(req: ChatIn, request: Request):
    origem = (request.headers.get("origin") or "").rstrip("/")
    if origem not in ALLOWED:
        raise HTTPException(status_code=403, detail="origin")
    ip = request.client.host if request.client else "?"
    _checar_limites(ip)
    try:
        resposta = agent.conversar(
            req.resumo.model_dump(), req.texto, [m.model_dump() for m in req.historico]
        )
    except Exception as e:  # registramos só o tipo do erro, nunca o conteúdo das conversas
        status = getattr(e, "status_code", None)
        log.warning("Falha na IA: %s status=%s msg=%s", type(e).__name__, status, str(e)[:200])
        if status == 429:
            raise HTTPException(status_code=429, detail="busy")
        raise HTTPException(status_code=502, detail="ai_error")
    return {"resposta": str(resposta)[:1500]}
