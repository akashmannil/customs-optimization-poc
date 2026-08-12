"""Customs Optimization Engine — FastAPI application."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import close_pool, connection, get_pool
from .api import (
    graph_api,
    plans,
    products,
    recommend,
    reference,
    reports,
    rules,
    upload,
    workbench,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await get_pool()
    yield
    await close_pool()


app = FastAPI(
    title="Customs Optimization Engine — POC",
    version="0.1.0",
    description="Local-first AI for duty reduction & margin optimization.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(upload.router)
app.include_router(products.router)
app.include_router(recommend.router)
app.include_router(recommend.corrections_router)
app.include_router(workbench.router)
app.include_router(plans.router)
app.include_router(graph_api.router)
app.include_router(reports.router)
app.include_router(reference.router)
app.include_router(rules.router)
app.include_router(rules.guidance_router)


@app.get("/api/health", tags=["meta"])
async def health():
    """DB connectivity + whether setup (embeddings/graph) has been run."""
    info: dict = {
        "status": "ok",
        "llm_provider": settings.llm_provider,
        "embed_provider": settings.embed_provider,
        "embed_dim": settings.embed_dim,
        "confidence_threshold": settings.confidence_threshold,
        # Whether inference stays on this machine. The rule layer reads customs
        # instruments and product documents, so this is the security property the
        # deployment actually turns on.
        "local_first": settings.llm_provider in ("mock", "ollama"),
        "allow_remote_rule_fetch": settings.allow_remote_rule_fetch,
        "default_jurisdiction": settings.default_jurisdiction,
        "default_currency": settings.default_currency,
        "as_of": date.today().isoformat(),
    }
    try:
        async with connection() as conn, conn.cursor() as cur:
            await cur.execute(
                "SELECT count(*) AS n FROM hs_codes WHERE embedding IS NOT NULL"
            )
            info["hs_codes_embedded"] = (await cur.fetchone())["n"]
            await cur.execute(
                "SELECT count(*) AS n FROM cypher('customs', $$ MATCH (n) RETURN n $$) "
                "AS (v agtype)"
            )
            info["graph_nodes"] = (await cur.fetchone())["n"]
            await cur.execute(
                "SELECT count(*) AS n FROM rule_versions WHERE status = 'active'"
            )
            info["active_rule_versions"] = (await cur.fetchone())["n"]
            await cur.execute(
                "SELECT count(*) AS n FROM rule_changes WHERE status = 'proposed'"
            )
            info["pending_rule_changes"] = (await cur.fetchone())["n"]
            await cur.execute("SELECT iso, name, currency FROM jurisdictions ORDER BY iso")
            info["jurisdictions"] = await cur.fetchall()
        info["setup_complete"] = info["hs_codes_embedded"] > 0 and info["graph_nodes"] > 0
    except Exception as exc:  # surface DB/setup problems instead of 500s
        info["status"] = "degraded"
        info["error"] = str(exc)
        info["setup_complete"] = False
    return info
