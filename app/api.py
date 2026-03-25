# app/api.py
import os
import time
import json
import logging
from uuid import uuid4
from typing import Optional, List, Dict, Any
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from dotenv import load_dotenv

# --- Load only OPENAI_API_KEY from projekt/.env ---
PROJECT_ROOT = Path(__file__).resolve().parents[1]  # projekt/
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

from app.rag import build_index, retrieve, answer_with_citations  # noqa: E402

# -----------------------------
# CONFIG (no extra .env needed)
# -----------------------------
DATA_DIR = str(PROJECT_ROOT / "data")
PERSIST_DIR = str(PROJECT_ROOT / ".chroma")

DEFAULT_EMBED_MODEL = "text-embedding-3-small"
DEFAULT_LLM_MODEL = "gpt-4o-mini"
MAX_DISTANCE = 0.65

ALLOWED_LLM_MODELS = {"gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"}

# -----------------------------
# LOGGING
# -----------------------------
logger = logging.getLogger("rag_api")
logger.setLevel(logging.INFO)
if not logger.handlers:
    h = logging.StreamHandler()
    h.setLevel(logging.INFO)
    logger.addHandler(h)

def log_event(event: str, **fields: Any) -> None:
    payload = {"event": event, "ts": time.time(), **fields}
    logger.info(json.dumps(payload, ensure_ascii=False))

# -----------------------------
# RATE LIMIT (basic token bucket)
# -----------------------------
RATE_LIMIT_RPS = 2.0
RATE_LIMIT_BURST = 10

_buckets: Dict[str, Dict[str, float]] = {}
def rate_limit_ok(key: str) -> bool:
    now = time.time()
    b = _buckets.get(key)
    if not b:
        _buckets[key] = {"tokens": float(RATE_LIMIT_BURST), "t": now}
        return True
    elapsed = now - b["t"]
    b["t"] = now
    b["tokens"] = min(float(RATE_LIMIT_BURST), b["tokens"] + elapsed * RATE_LIMIT_RPS)
    if b["tokens"] < 1.0:
        return False
    b["tokens"] -= 1.0
    return True

app = FastAPI(title="RAG Copilot API", version="1.1.2")

# -----------------------------
# REQUEST ID middleware
# -----------------------------
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    rid = request.headers.get("X-Request-ID") or str(uuid4())
    request.state.request_id = rid

    ip = request.client.host if request.client else "unknown"
    if not rate_limit_ok(ip):
        log_event("rate_limited", request_id=rid, ip=ip, path=str(request.url.path))
        raise HTTPException(status_code=429, detail="Rate limit exceeded")

    start = time.time()
    resp = await call_next(request)
    latency_ms = int((time.time() - start) * 1000)

    resp.headers["X-Request-ID"] = rid
    log_event("http_request", request_id=rid, ip=ip, method=request.method, path=str(request.url.path), latency_ms=latency_ms)
    return resp

# -----------------------------
# Pydantic models
# -----------------------------
class IndexRequest(BaseModel):
    chunk_size: int = Field(900, ge=200, le=2000)
    overlap: int = Field(150, ge=0, le=500)
    embed_model: str = Field(DEFAULT_EMBED_MODEL, min_length=1)

class SourceItem(BaseModel):
    source: str
    distance: float
    chunk_index: Optional[int] = None
    start_char: Optional[int] = None
    end_char: Optional[int] = None
    text: Optional[str] = None

class AnswerRequest(BaseModel):
    question: str = Field(..., min_length=1)
    k: int = Field(5, ge=1, le=20)
    model: str = Field(DEFAULT_LLM_MODEL, min_length=1)
    embed_model: str = Field(DEFAULT_EMBED_MODEL, min_length=1)

class AnswerResponse(BaseModel):
    request_id: str
    answer: str
    model_requested: str
    latency_ms: int
    retrieval: Dict[str, Any]
    sources: List[SourceItem]

@app.get("/health")
def health():
    return {
        "ok": True,
        "data_dir": DATA_DIR,
        "persist_dir": PERSIST_DIR,
        "openai_key_present": bool(os.getenv("OPENAI_API_KEY")),
    }

@app.post("/index")
def index(req: IndexRequest, request: Request):
    rid = request.state.request_id
    t0 = time.time()

    # Preflight: tydliga fel (inte 500)
    data_path = Path(DATA_DIR)
    if not data_path.exists():
        raise HTTPException(status_code=400, detail=f"DATA_DIR does not exist: {DATA_DIR}")
    if not data_path.is_dir():
        raise HTTPException(status_code=400, detail=f"DATA_DIR is not a directory: {DATA_DIR}")

    Path(PERSIST_DIR).mkdir(parents=True, exist_ok=True)

    try:
        stats = build_index(
            data_dir=DATA_DIR,
            persist_dir=PERSIST_DIR,
            chunk_size=req.chunk_size,
            overlap=req.overlap,
            embed_model=req.embed_model,
        )
    except Exception as e:
        log_event("index_error", request_id=rid, error=repr(e))
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")

    latency_ms = int((time.time() - t0) * 1000)
    log_event("index_done", request_id=rid, **(stats or {}))
    return {"request_id": rid, "latency_ms": latency_ms, "stats": stats}

@app.post("/answer", response_model=AnswerResponse)
def answer(req: AnswerRequest, request: Request):
    rid = request.state.request_id
    t0 = time.time()

    if req.model not in ALLOWED_LLM_MODELS:
        raise HTTPException(status_code=400, detail=f"Model not allowed: {req.model}")

    try:
        ctx = retrieve(
            persist_dir=PERSIST_DIR,
            query=req.question,
            k=req.k,
            embed_model=req.embed_model,
        )

        ans, used = answer_with_citations(
            question=req.question,
            contexts=ctx,
            model=req.model,
            max_distance=MAX_DISTANCE,
        )

    except Exception as e:
        log_event("answer_error", request_id=rid, error=repr(e))
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")

    latency_ms = int((time.time() - t0) * 1000)

    sources: List[SourceItem] = []
    for c in ctx:
        sources.append(SourceItem(
            source=c.get("source", "unknown"),
            distance=float(c.get("distance", 0.0)),
            chunk_index=c.get("chunk_index"),
            start_char=c.get("start_char"),
            end_char=c.get("end_char"),
            text=(c.get("text") or "")[:300],
        ))

    retrieval_meta = {
        "k": req.k,
        "max_distance_threshold": MAX_DISTANCE,
        "min_distance": min([float(c.get("distance", 999)) for c in ctx], default=None),
        "used_source_indices": used,
    }

    log_event("answer_done", request_id=rid, latency_ms=latency_ms, model=req.model, k=req.k, retrieval=retrieval_meta)

    return AnswerResponse(
        request_id=rid,
        answer=ans,
        model_requested=req.model,
        latency_ms=latency_ms,
        retrieval=retrieval_meta,
        sources=sources,
    )
