"""
URL Shortener service.

Endpoints:
    POST /shorten             create a short code for a URL (optional vanity code, optional TTL)
    GET  /{code}               redirect to the target URL, recording a click event
    GET  /analytics/{code}     return click analytics for a code
    GET  /healthz               liveness check

Run:
    uvicorn product.app:app --reload --port 8000
"""
from __future__ import annotations

import os
import random
import string
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse

from product import db
from product.models import AnalyticsResponse, ShortenRequest, ShortenResponse

CODE_ALPHABET = string.ascii_letters + string.digits
CODE_LENGTH = 7
BASE_URL = os.environ.get("SHORTENER_BASE_URL", "http://localhost:8000")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="URL Shortener", version="1.0.0", lifespan=lifespan)


def _generate_code() -> str:
    for _ in range(10):
        candidate = "".join(random.choices(CODE_ALPHABET, k=CODE_LENGTH))
        if not db.code_exists(candidate):
            return candidate
    raise RuntimeError("failed to generate a unique code after 10 attempts")


@app.post("/shorten", response_model=ShortenResponse)
def shorten(req: ShortenRequest):
    if req.vanity_code:
        if db.code_exists(req.vanity_code):
            raise HTTPException(status_code=409, detail=f"vanity_code '{req.vanity_code}' already in use")
        code = req.vanity_code
        is_vanity = True
    else:
        code = _generate_code()
        is_vanity = False

    expires_at = (time.time() + req.ttl_seconds) if req.ttl_seconds else None
    db.insert_mapping(code, req.target_url, expires_at, is_vanity)

    return ShortenResponse(
        code=code,
        short_url=f"{BASE_URL}/{code}",
        target_url=req.target_url,
        expires_at=expires_at,
    )


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/analytics/{code}", response_model=AnalyticsResponse)
def analytics(code: str):
    if not db.code_exists(code):
        raise HTTPException(status_code=404, detail="short code not found")
    stats = db.get_click_stats(code)
    return AnalyticsResponse(code=code, total_clicks=stats["total_clicks"], by_referrer=stats["by_referrer"])


# NOTE: this catch-all redirect route MUST be registered last -- FastAPI/Starlette
# matches routes in registration order, and /{code} would otherwise shadow both
# /healthz and /analytics/{code} (caught by the test suite during development; see SUMMARY.md).
@app.get("/{code}")
def redirect(code: str, referrer: str | None = None):
    mapping = db.get_mapping(code)
    if not mapping:
        raise HTTPException(status_code=404, detail="short code not found")
    if mapping["expires_at"] is not None and mapping["expires_at"] < time.time():
        raise HTTPException(status_code=410, detail="short link has expired")

    db.record_click(code, referrer)
    return RedirectResponse(url=mapping["target_url"], status_code=302)
