"""
Tafsir Fi Zilal - REST API
FastAPI server with in-memory LRU cache connected to SQLite.
"""

import sqlite3
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Path as FPath
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from cachetools import TTLCache
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

# ── Config ──────────────────────────────────────────────────────────
DB_PATH = "tafsir.db"
CACHE_MAXSIZE = 10_000
CACHE_TTL = 86_400  # 24 hours (tafsir never changes)

# ── Init ────────────────────────────────────────────────────────────
app = FastAPI(
    title="Tafsir Fi Zilal API",
    description="REST API for Quranic Tafsir by Surah and Ayah range",
    version="1.0.0",
)

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

cache = TTLCache(maxsize=CACHE_MAXSIZE, ttl=CACHE_TTL)


def get_db():
    """Get a thread-local database connection"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ── Schemas ─────────────────────────────────────────────────────────

class TafsirResponse(BaseModel):
    tafsir: dict = Field(..., example={"text": "Allah! There is no deity except Him..."})


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None


# ── Helpers ─────────────────────────────────────────────────────────

def validate_surah(surah: int):
    if not 1 <= surah <= 114:
        raise HTTPException(
            status_code=400,
            detail=f"Surah must be between 1-114, got {surah}",
        )


def validate_ayah(ayah: int, label: str = "ayah"):
    if ayah < 1:
        raise HTTPException(
            status_code=400,
            detail=f"{label} must be >= 1, got {ayah}",
        )


# ── Endpoints ───────────────────────────────────────────────────────

@app.get("/")
@limiter.limit("30/minute")
def root(request=None):
    return {
        "api": "Tafsir Fi Zilal",
        "version": "1.0.0",
        "docs": "/docs",
        "endpoints": [
            "/api/v1/tafsir/{tafsir_id}/by_ayah/{surah}:{ayah}",
            "/api/v1/tafsir/{tafsir_id}/by_range/{surah}/{ayah_start}-{ayah_end}",
        ],
    }


@app.get(
    "/api/v1/tafsir/{tafsir_id}/by_ayah/{surah}:{ayah}",
    response_model=TafsirResponse,
    responses={404: {"model": ErrorResponse}},
)
@limiter.limit("60/minute")
def get_by_ayah(
    tafsir_id: str,
    surah: int,
    ayah: int,
    request=None,
):
    """Get tafsir for a single ayah (or range containing that ayah)"""
    validate_surah(surah)
    validate_ayah(ayah)

    cache_key = f"{tafsir_id}:{surah}:{ayah}:{ayah}"
    if cache_key in cache:
        return JSONResponse(content=cache[cache_key])

    conn = get_db()
    try:
        row = conn.execute(
            """SELECT tafsir_text, footnotes, surah, ayah_start, ayah_end
               FROM tafsir_entries
               WHERE tafsir_id = ?
                 AND surah = ?
                 AND ayah_start <= ?
                 AND ayah_end >= ?
               LIMIT 1""",
            (tafsir_id, surah, ayah, ayah),
        ).fetchone()

        if not row:
            raise HTTPException(
                status_code=404,
                detail=f"No tafsir found for {tafsir_id}, surah {surah}, ayah {ayah}",
            )

        result = {
            "tafsir": {
                "text": row["tafsir_text"],
                "surah": row["surah"],
                "ayah_start": row["ayah_start"],
                "ayah_end": row["ayah_end"],
            }
        }
        cache[cache_key] = result
        return JSONResponse(content=result)
    finally:
        conn.close()


@app.get(
    "/api/v1/tafsir/{tafsir_id}/by_range/{surah}/{ayah_start}-{ayah_end}",
    responses={404: {"model": ErrorResponse}},
)
@limiter.limit("60/minute")
def get_by_range(
    tafsir_id: str,
    surah: int,
    ayah_start: int,
    ayah_end: int,
    request=None,
):
    """Get all tafsir entries within an ayah range"""
    validate_surah(surah)
    validate_ayah(ayah_start, "ayah_start")
    validate_ayah(ayah_end, "ayah_end")

    if ayah_start > ayah_end:
        raise HTTPException(
            status_code=400,
            detail=f"ayah_start ({ayah_start}) must be <= ayah_end ({ayah_end})",
        )

    cache_key = f"{tafsir_id}:{surah}:{ayah_start}:{ayah_end}"
    if cache_key in cache:
        return JSONResponse(content=cache[cache_key])

    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT tafsir_text, footnotes, surah, ayah_start, ayah_end
               FROM tafsir_entries
               WHERE tafsir_id = ?
                 AND surah = ?
                 AND ayah_start >= ?
                 AND ayah_end <= ?
               ORDER BY ayah_start""",
            (tafsir_id, surah, ayah_start, ayah_end),
        ).fetchall()

        if not rows:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"No tafsir found for {tafsir_id}, "
                    f"surah {surah}, range {ayah_start}-{ayah_end}"
                ),
            )

        results = [
            {
                "surah": r["surah"],
                "ayah_start": r["ayah_start"],
                "ayah_end": r["ayah_end"],
                "text": r["tafsir_text"],
            }
            for r in rows
        ]
        result = {"tafsir": results}
        cache[cache_key] = result
        return JSONResponse(content=result)
    finally:
        conn.close()


# ── Run ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)