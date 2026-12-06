"""HTTP surface for the Brambleohm draft agent."""

from __future__ import annotations

import logging
import os
import re
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from app import __version__
from app.context import request_id_var
from app.knowledge import Knowledge
from app.polish import llm_configured
from app.schemas import SuggestRequest, SuggestResponse
from app.service import build_suggestion, validate_knowledge

logger = logging.getLogger("support_agent")
_TICKET_RE = re.compile(r"T-\d{3,8}")


def configure_logging() -> None:
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    knowledge = Knowledge.load()
    validate_knowledge(knowledge)
    app.state.knowledge = knowledge
    logger.info(
        "knowledge_loaded faq=%s catalog=%s orders=%s",
        len(knowledge.faq),
        len(knowledge.catalog),
        len(knowledge.orders),
    )
    yield


app = FastAPI(
    title="Brambleohm support draft agent",
    summary="Classifies a customer message and returns a suggested draft. It never sends it.",
    version=__version__,
    lifespan=lifespan,
)


@app.middleware("http")
async def request_logger(request: Request, call_next):
    incoming = request.headers.get("x-request-id", "").strip()
    request_id = incoming[:40] if incoming else uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    token = request_id_var.set(request_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "http method=%s path=%s status=500 elapsed_ms=%.1f request_id=%s",
            request.method,
            request.url.path,
            (time.perf_counter() - started) * 1000,
            request_id,
        )
        raise
    finally:
        request_id_var.reset(token)
    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info(
        "http method=%s path=%s status=%s elapsed_ms=%.1f request_id=%s",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
        request_id,
    )
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled path=%s", request.url.path)
    request_id = getattr(request.state, "request_id", "-")
    return JSONResponse(
        status_code=500,
        content={"detail": "internal error", "request_id": request_id},
    )


@app.get("/health")
def health() -> Response:
    # Literal body so the probe payload is exactly {"status": "ok"}.
    return Response(content='{"status": "ok"}', media_type="application/json")


@app.get("/")
def root() -> dict:
    return {
        "service": "brambleohm-support-agent",
        "brand": "Brambleohm",
        "mode": "draft_only",
        "auto_send": False,
        "llm_configured": llm_configured(),
        "docs": "/docs",
        "endpoints": {
            "health": "GET /health",
            "suggest": "POST /v1/suggest",
            "faq": "GET /v1/faq",
            "catalog": "GET /v1/catalog",
        },
    }


@app.get("/v1/faq")
def list_faq(request: Request) -> list[dict]:
    knowledge: Knowledge = request.app.state.knowledge
    return [
        {
            "source_id": doc.source_id,
            "title": doc.title,
            "snippet": doc.snippet,
            "classifications": list(doc.classifications),
        }
        for doc in knowledge.faq
    ]


@app.get("/v1/catalog")
def list_catalog(request: Request) -> list[dict]:
    knowledge: Knowledge = request.app.state.knowledge
    docs = sorted(knowledge.catalog.values(), key=lambda doc: doc.sku or "")
    return [{"sku": doc.sku, "name": doc.title, "summary": doc.snippet} for doc in docs]


@app.post("/v1/suggest", response_model=SuggestResponse)
async def suggest(payload: SuggestRequest, request: Request) -> SuggestResponse:
    started = time.perf_counter()
    result = await build_suggestion(payload, request.app.state.knowledge)
    ticket = "-"
    if payload.ticket_id and _TICKET_RE.fullmatch(payload.ticket_id.upper()):
        ticket = payload.ticket_id.upper()
    logger.info(
        "suggest request_id=%s ticket=%s chars=%s classification=%s disposition=%s "
        "confidence=%.2f polished=%s rules=%s sources=%s elapsed_ms=%.1f",
        request_id_var.get(),
        ticket,
        len(payload.message),
        result.classification,
        result.disposition,
        result.confidence,
        result.polished,
        ",".join(result.rules),
        ",".join(src.source_id for src in result.sources),
        (time.perf_counter() - started) * 1000,
    )
    return result
