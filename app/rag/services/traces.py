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
        "sources": detail.get("sources", []),
    }


async def trace_stats() -> Dict[str, Any]:
    """Aggregate statistics from the database (raw SQL for compatibility)."""
    from tortoise import Tortoise
    conn = Tortoise.get_connection("sqlite")
    rows = await conn.execute_query("""
        SELECT count(*) as total,
               SUM(CASE WHEN status='succeeded' THEN 1 ELSE 0 END) as ok,
               SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) as failed,
               COALESCE(AVG(duration_ms),0) as avg_ms,
               COALESCE(SUM(estimated_cost),0) as total_cost,
               COALESCE(SUM(input_tokens),0) as total_in,
               COALESCE(SUM(output_tokens),0) as total_out
        FROM rag_query_log
    """)
    r = rows[1][0] if rows[1] else None
    if r is None or not r["total"]:
        return {"total": 0}
    return {
        "total": r["total"],
        "ok": r["ok"] or 0,
        "error": r["failed"] or 0,
        "avg_duration_ms": round(r["avg_ms"] or 0, 1),
        "total_cost_usd": round(float(r["total_cost"] or 0), 6),
        "total_tokens": (r["total_in"] or 0) + (r["total_out"] or 0),
    }


def _parse_detail(detail_json: Optional[str]) -> Dict[str, Any]:
    if not detail_json:
        return {}
    try:
        return json.loads(detail_json)
    except (json.JSONDecodeError, TypeError):
        return {}
