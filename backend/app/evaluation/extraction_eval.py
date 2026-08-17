"""Extraction eval: per-field precision/recall/F1 against ground truth."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models


def _norm(v: Any) -> str:
    if isinstance(v, str):
        return v.strip().lower()
    return str(v).strip().lower()


def _set_from(values: list[Any], key: str | None = None) -> set[str]:
    out: set[str] = set()
    for v in values or []:
        if isinstance(v, dict) and key:
            x = v.get(key)
            if x:
                out.add(_norm(x))
        else:
            out.add(_norm(v))
    return out


def _prf(pred: set[str], gold: set[str]) -> tuple[float, float, float]:
    if not pred and not gold:
        return 1.0, 1.0, 1.0
    tp = len(pred & gold)
    p = tp / max(len(pred), 1)
    r = tp / max(len(gold), 1)
    f = 2 * p * r / (p + r) if (p + r) else 0.0
    return p, r, f


async def evaluate_extraction(session: AsyncSession, ground_truth: dict[str, Any]) -> dict[str, Any]:
    docs = (await session.execute(select(models.Document))).scalars().all()
    gt_by_fname = ground_truth.get("documents", {})
    results: dict[str, dict[str, float]] = {"parties": {"p": 0, "r": 0, "f": 0, "n": 0},
                                              "dates": {"p": 0, "r": 0, "f": 0, "n": 0},
                                              "monetary_amounts": {"p": 0, "r": 0, "f": 0, "n": 0},
                                              "doc_type": {"acc": 0, "n": 0}}
    per_doc: list[dict[str, Any]] = []
    for doc in docs:
        gt = gt_by_fname.get(doc.filename, {}).get("fields", {})
        if not gt:
            continue
        fields_rows = (
            await session.execute(
                select(models.ExtractedField).where(models.ExtractedField.doc_id == doc.id)
            )
        ).scalars().all()
        field_map = {r.field_name: r.value for r in fields_rows}

        per: dict[str, Any] = {"filename": doc.filename}

        pred_parties = _set_from(field_map.get("parties", []) or [], key="name")
        gold_parties = _set_from(gt.get("parties", []), key="name") or _set_from(gt.get("parties", []))
        p, r, f = _prf(pred_parties, gold_parties)
        per["parties"] = {"p": p, "r": r, "f": f}
        results["parties"]["p"] += p; results["parties"]["r"] += r; results["parties"]["f"] += f; results["parties"]["n"] += 1

        pred_dates = _set_from(field_map.get("dates", []) or [], key="raw")
        gold_dates = _set_from(gt.get("dates", []), key="raw") or _set_from(gt.get("dates", []))
        p, r, f = _prf(pred_dates, gold_dates)
        per["dates"] = {"p": p, "r": r, "f": f}
        results["dates"]["p"] += p; results["dates"]["r"] += r; results["dates"]["f"] += f; results["dates"]["n"] += 1

        pred_amts = _set_from(field_map.get("monetary_amounts", []) or [], key="raw")
        gold_amts = _set_from(gt.get("monetary_amounts", []), key="raw") or _set_from(gt.get("monetary_amounts", []))
        p, r, f = _prf(pred_amts, gold_amts)
        per["monetary_amounts"] = {"p": p, "r": r, "f": f}
        results["monetary_amounts"]["p"] += p; results["monetary_amounts"]["r"] += r; results["monetary_amounts"]["f"] += f; results["monetary_amounts"]["n"] += 1

        gold_dt = _norm(gt.get("doc_type", "")) if gt.get("doc_type") else None
        if gold_dt:
            pred_dt = _norm(field_map.get("doc_type") or "")
            acc = 1.0 if pred_dt == gold_dt else 0.0
            per["doc_type"] = {"pred": pred_dt, "gold": gold_dt, "acc": acc}
            results["doc_type"]["acc"] += acc; results["doc_type"]["n"] += 1

        per_doc.append(per)

    summary: dict[str, Any] = {}
    for k in ("parties", "dates", "monetary_amounts"):
        n = max(results[k]["n"], 1)
        summary[k] = {
            "precision": results[k]["p"] / n,
            "recall": results[k]["r"] / n,
            "f1": results[k]["f"] / n,
            "n": results[k]["n"],
        }
    n = max(results["doc_type"]["n"], 1)
    summary["doc_type"] = {"accuracy": results["doc_type"]["acc"] / n, "n": results["doc_type"]["n"]}
    return {"summary": summary, "per_doc": per_doc}
