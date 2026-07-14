"""
Trace query service — reads exclusively from the database.

All trace data is stored in the RAGQueryLog table:
  - Compact fields: trace_id, question, duration, tokens, cost, status
  - detail_json (TEXT): full trace detail — steps array, answer, error, user, ts

list_traces / trace_stats → aggregate queries on compact fields
get_trace → returns detail_json parsed back to dict
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from tortoise.functions import Avg, Sum

from app.models import RAGQueryLog
from app.models.enums import RAGQueryStatus


async def list_traces(limit: int = 50, offset: int = 0) -> Dict[str, Any]:
    """Return paginated trace list from the database."""
    total = await RAGQueryLog.all().count()
    rows = (
        await RAGQueryLog.all()
        .order_by("-id")
        .offset(offset)
        .limit(limit)
    )

    items = []
    for r in rows:
        detail = _parse_detail(r.detail_json)
        items.append({
            "trace_id": r.trace_id,
            "ts": detail.get("ts") or (r.created_at.isoformat() if r.created_at else ""),
            "user": detail.get("user"),
            "question": r.question_summary or "",
            "status": "ok" if r.status == RAGQueryStatus.SUCCEEDED else "error",
            "total_ms": r.duration_ms,
            "tokens": {"prompt": r.input_tokens, "completion": r.output_tokens,
                       "total": r.input_tokens + r.output_tokens},
            "cost_usd": float(r.estimated_cost) if r.estimated_cost else 0,
            "step_count": len(detail.get("steps", [])),
            "answer": (detail.get("answer") or "")[:200],
        })
    return {"items": items, "total": total, "limit": limit, "offset": offset}


async def get_trace(trace_id: str) -> Optional[Dict[str, Any]]:
    """Get full trace detail from database."""
    row = await RAGQueryLog.filter(trace_id=trace_id).first()
    if row is None:
        return None

    detail = _parse_detail(row.detail_json)
    return {
        "trace_id": row.trace_id,
        "ts": detail.get("ts") or (row.created_at.isoformat() if row.created_at else ""),
        "user": detail.get("user"),
        "question": row.question_summary or "",
        "status": "ok" if row.status == RAGQueryStatus.SUCCEEDED else "error",
        "total_ms": row.duration_ms,
        "tokens": {"prompt": row.input_tokens, "completion": row.output_tokens,
                   "total": row.input_tokens + row.output_tokens},
        "cost_usd": float(row.estimated_cost) if row.estimated_cost else 0,
        "steps": detail.get("steps", []),
        "answer": detail.get("answer", ""),
        "error": detail.get("error"),
    }


async def trace_stats() -> Dict[str, Any]:
    """Aggregate statistics from the database."""
    total = await RAGQueryLog.all().count()
    if total == 0:
        return {"total": 0}

    succeeded = await RAGQueryLog.filter(status=RAGQueryStatus.SUCCEEDED).count()
    failed = await RAGQueryLog.filter(status=RAGQueryStatus.FAILED).count()

    agg = await RAGQueryLog.annotate().aggregate(
        avg_ms=Avg("duration_ms"),
        total_cost=Sum("estimated_cost"),
        total_input=Sum("input_tokens"),
        total_output=Sum("output_tokens"),
    )

    return {
        "total": total,
        "ok": succeeded,
        "error": failed,
        "avg_duration_ms": round(agg.get("avg_ms") or 0, 1),
        "total_cost_usd": round(float(agg.get("total_cost") or 0), 6),
        "total_tokens": (agg.get("total_input") or 0) + (agg.get("total_output") or 0),
    }


def _parse_detail(detail_json: Optional[str]) -> Dict[str, Any]:
    if not detail_json:
        return {}
    try:
        return json.loads(detail_json)
    except (json.JSONDecodeError, TypeError):
        return {}
