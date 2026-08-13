"""
FastAPI application — Football Player Valuation Database.

Run:  uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from db.connection import init_db
from api.routes import players, market_values, clubs, ratings, providers, positions, competitions

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # On startup, ensure tables exist (dev convenience; use alembic in prod)
    init_db()
    yield


app = FastAPI(
    title="Football Player Valuation Database",
    description="Sustainable player valuation — market values by provider/date, "
                "with cross-provider ID mapping and historical snapshots.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(players.router)
app.include_router(market_values.router)
app.include_router(clubs.router)
app.include_router(ratings.router)
app.include_router(providers.router)
app.include_router(positions.router)
app.include_router(competitions.router)

# Phase 13 — frontend (Vue 3 + ECharts, single-page app)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", tags=["frontend"], include_in_schema=False)
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/health", tags=["health"])
def health():
    return {"status": "healthy"}
