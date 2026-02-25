"""
main.py
-------
FastAPI application exposing the Valid Person Finder API.

Endpoints
---------
POST /find-person   – main pipeline endpoint
GET  /health        – health check
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from backend.models import APIResponse, PersonQuery
from backend.pipeline import run_pipeline

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s – %(message)s",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Valid Person Finder API starting up…")
    yield
    logger.info("Valid Person Finder API shutting down…")


app = FastAPI(
    title       = "Valid Person Finder",
    description = "Finds a person's name given a company and designation using public search sources.",
    version     = "1.0.0",
    lifespan    = lifespan,
)

# Allow the frontend (any origin during dev) to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins     = ["*"],
    allow_methods     = ["GET", "POST"],
    allow_headers     = ["*"],
)

# Serve frontend static files at root "/"
import os
_FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.isdir(_FRONTEND_DIR):
    app.mount("/app", StaticFiles(directory=_FRONTEND_DIR, html=True), name="frontend")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def root():
    """Redirect root to the frontend UI."""
    return RedirectResponse(url="/app")


@app.get("/health", tags=["meta"])
def health():
    """Quick liveness check."""
    return {"status": "ok", "service": "valid-person-finder"}


@app.post("/find-person", response_model=APIResponse, tags=["core"])
def find_person(query: PersonQuery) -> APIResponse:
    """
    Given a company name and designation, search public sources and
    return the person's first name, last name, source URL, and
    confidence score.

    **Example request body**
    ```json
    { "company": "Facebook", "designation": "CEO" }
    ```
    """
    logger.info("Received request: company=%r designation=%r", query.company, query.designation)

    try:
        result = run_pipeline(query)
    except Exception as exc:
        logger.exception("Unhandled pipeline error")
        raise HTTPException(status_code=500, detail=str(exc))

    return result


# ---------------------------------------------------------------------------
# Entry point (dev)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
