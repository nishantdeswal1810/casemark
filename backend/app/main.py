from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import build_router
from app.db.base import init_db
from app.retrieval.bm25_index import load_bm25_from_disk

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    try:
        load_bm25_from_disk()
    except Exception as exc:  # noqa: BLE001
        logger.warning("bm25 load skipped: %s", exc)
    yield


app = FastAPI(title="Casemark", lifespan=lifespan)
# Accept any localhost / 127.0.0.1 port for dev (Next.js auto-shifts to 3001/3002… when 3000 is busy).
# In production replace `allow_origin_regex` with an explicit allow_origins list.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)
app.include_router(build_router())


@app.get("/health")
async def health():
    return {"ok": True, "service": "casemark"}
