from fastapi import APIRouter

from . import documents, drafts, playbook, metrics, eval as eval_api


def build_router() -> APIRouter:
    r = APIRouter()
    r.include_router(documents.router)
    r.include_router(drafts.router)
    r.include_router(playbook.router)
    r.include_router(metrics.router)
    r.include_router(eval_api.router)
    return r
