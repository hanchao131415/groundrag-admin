"""Admin dashboard statistics — operational and token-usage metrics."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List

from tortoise import Tortoise



async def dashboard() -> Dict[str, Any]:
    return {
        "operational": await _operational_metrics(),
        "latency": await _latency_breakdown(),
        "token_usage": await _token_usage(),
        "daily": await _daily_trend(),
    }


async def _operational_metrics() -> Dict[str, Any]:
    conn = Tortoise.get_connection("sqlite")
    rows = await conn.execute_query("""
        SELECT count(*) as total,
               SUM(CASE WHEN status='succeeded' THEN 1 ELSE 0 END) as ok,
               SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) as failed,
               COALESCE(SUM(input_tokens),0) as total_in,
               COALESCE(SUM(output_tokens),0) as total_out,
               COALESCE(SUM(estimated_cost),0) as total_cost
        FROM rag_query_log
    """)
    r = rows[1][0] if rows[1] else None
    if r is None:
        return {"total_queries": 0, "success_rate": 0, "total_tokens": 0, "total_cost": 0}
    total = r["total"] or 0
    if total == 0:
        return {"total_queries": 0, "success_rate": 0, "total_tokens": 0, "total_cost": 0}
    ok = r["ok"] or 0
    return {
        "total_queries": total, "succeeded": ok, "failed": r["failed"] or 0,
        "success_rate": round(ok / total * 100, 1),
        "total_input_tokens": r["total_in"] or 0,
        "total_output_tokens": r["total_out"] or 0,
        "total_tokens": (r["total_in"] or 0) + (r["total_out"] or 0),
        "total_cost_usd": round(float(r["total_cost"] or 0), 6),
    }


async def _latency_breakdown() -> Dict[str, Any]:
    conn = Tortoise.get_connection("sqlite")
    rows = await conn.execute_query("""
        SELECT COALESCE(AVG(duration_ms),0) as avg_ms,
               SUM(CASE WHEN duration_ms < 500 THEN 1 ELSE 0 END) as fast,
               SUM(CASE WHEN duration_ms >= 500 AND duration_ms < 2000 THEN 1 ELSE 0 END) as medium,
               SUM(CASE WHEN duration_ms >= 2000 AND duration_ms < 5000 THEN 1 ELSE 0 END) as slow,
               SUM(CASE WHEN duration_ms >= 5000 THEN 1 ELSE 0 END) as timeout
        FROM rag_query_log
    """)
    r = rows[1][0] if rows[1] else None
    if r is None:
        return {"avg_ms": 0, "distribution": {"fast": 0, "medium": 0, "slow": 0, "timeout": 0}}
    return {
        "avg_ms": round(r["avg_ms"] or 0, 1),
        "distribution": {
            "fast": r["fast"] or 0, "medium": r["medium"] or 0,
            "slow": r["slow"] or 0, "timeout": r["timeout"] or 0,
        },
    }


async def _evaluation_metrics() -> Dict[str, Any]:
    conn = Tortoise.get_connection("sqlite")
    # 评估样本是可选能力；旧数据库尚未迁移时返回空状态，不影响仪表板其它指标。
    try:
        rows = await conn.execute_query("SELECT count(*) as total FROM rag_eval_sample")
    except Exception:
        return {"samples": 0, "evaluated": 0, "avg_precision": 0, "avg_recall": 0, "avg_f1": 0, "k": 5, "has_data": False}
    total = rows[1][0]["total"] if rows[1] else 0
    if total == 0:
        return {"samples": 0, "avg_precision": 0, "avg_recall": 0, "avg_f1": 0, "k": 5, "has_data": False}

    # Compute P/R/F1 for each sample
    rows = await conn.execute_query("SELECT id, relevant_doc_ids, retrieved_doc_ids, k_value FROM rag_eval_sample")
    precisions, recalls, f1s = [], [], []
    for row in rows[1]:
        if row["relevant_doc_ids"] and row["retrieved_doc_ids"]:
            relevant = set(_parse_ids(row["relevant_doc_ids"])[:row["k_value"]])
            retrieved = set(_parse_ids(row["retrieved_doc_ids"])[:row["k_value"]])
            if relevant and retrieved:
                tp = len(relevant & retrieved)
                p = tp / len(retrieved)
                r = tp / len(relevant)
                f1 = 2 * p * r / (p + r) if (p + r) > 0 else 0.0
                precisions.append(round(p, 4))
                recalls.append(round(r, 4))
                f1s.append(round(f1, 4))

    n = len(precisions)
    return {
        "samples": total, "evaluated": n,
        "avg_precision": round(sum(precisions) / n, 4) if n else 0,
        "avg_recall": round(sum(recalls) / n, 4) if n else 0,
        "avg_f1": round(sum(f1s) / n, 4) if n else 0,
        "k": 5, "has_data": n > 0,
    }


async def _token_usage() -> Dict[str, Any]:
    """Return token split and average usage for the query log."""
    conn = Tortoise.get_connection("sqlite")
    rows = await conn.execute_query("""
        SELECT COALESCE(SUM(input_tokens), 0) AS input_tokens,
               COALESCE(SUM(output_tokens), 0) AS output_tokens,
               COALESCE(AVG(input_tokens), 0) AS avg_input_tokens,
               COALESCE(AVG(output_tokens), 0) AS avg_output_tokens,
               COUNT(*) AS queries
        FROM rag_query_log
    """)
    r = dict(rows[1][0]) if rows[1] else {}
    return {
        "input_tokens": r.get("input_tokens", 0) or 0,
        "output_tokens": r.get("output_tokens", 0) or 0,
        "total_tokens": (r.get("input_tokens", 0) or 0) + (r.get("output_tokens", 0) or 0),
        "avg_input_tokens": round(r.get("avg_input_tokens", 0) or 0, 1),
        "avg_output_tokens": round(r.get("avg_output_tokens", 0) or 0, 1),
        "queries": r.get("queries", 0) or 0,
    }


async def _daily_trend() -> List[Dict[str, Any]]:
    conn = Tortoise.get_connection("sqlite")
    seven_days_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    rows = await conn.execute_query("""
        SELECT date(created_at) as day, count(*) as cnt,
               SUM(CASE WHEN status='succeeded' THEN 1 ELSE 0 END) as ok,
               COALESCE(SUM(input_tokens),0) as in_tok,
               COALESCE(SUM(output_tokens),0) as out_tok,
               COALESCE(SUM(estimated_cost),0) as cost
        FROM rag_query_log WHERE created_at >= ? GROUP BY day ORDER BY day
    """, [seven_days_ago])
    return [
        {
            "day": r["day"], "total": r["cnt"], "ok": r["ok"],
            "input_tokens": r["in_tok"], "output_tokens": r["out_tok"],
            "cost_usd": round(float(r["cost"] or 0), 6),
        }
        for r in (rows[1] or [])
    ]


def _parse_ids(ids_str: str) -> List[int]:
    return [int(x.strip()) for x in ids_str.split(",") if x.strip().isdigit()]
