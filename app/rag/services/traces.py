"""Trace query service — reads JSONL trace files for the API layer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional


TRACE_DIR = Path("data/traces")
TRACE_FILE = TRACE_DIR / "trace.jsonl"


def _read_all_traces() -> List[Dict[str, Any]]:
    """Read all trace records from the JSONL file, most recent first."""
    if not TRACE_FILE.exists():
        return []
    traces = []
    with open(TRACE_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    traces.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    traces.reverse()
    return traces


def list_traces(limit: int = 50, offset: int = 0) -> Dict[str, Any]:
    """Return paginated trace summary list."""
    all_traces = _read_all_traces()
    total = len(all_traces)
    page = all_traces[offset : offset + limit]

    items = []
    for t in page:
        items.append({
            "trace_id": t.get("trace_id", ""),
            "ts": t.get("ts", ""),
            "user": t.get("user"),
            "question": t.get("question", ""),
            "status": t.get("status", "ok"),
            "total_ms": t.get("total_ms", 0),
            "tokens": t.get("tokens", {}),
            "cost_usd": t.get("cost_usd", 0),
            "step_count": len(t.get("steps", [])),
            "answer": t.get("answer", "")[:200],
        })
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def get_trace(trace_id: str) -> Optional[Dict[str, Any]]:
    """Get full detail of a single trace by ID."""
    if not TRACE_FILE.exists():
        return None
    with open(TRACE_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("trace_id") == trace_id:
                return record
    return None


def trace_stats() -> Dict[str, Any]:
    """Aggregate statistics across all traces."""
    traces = _read_all_traces()
    total = len(traces)
    if total == 0:
        return {"total": 0}

    ok_count = sum(1 for t in traces if t.get("status") == "ok")
    total_ms = sum(t.get("total_ms", 0) for t in traces)
    total_cost = sum(t.get("cost_usd", 0) for t in traces)
    total_tokens = sum(t.get("tokens", {}).get("total", 0) for t in traces)
    avg_ms = total_ms / total if total else 0

    return {
        "total": total,
        "ok": ok_count,
        "error": total - ok_count,
        "avg_duration_ms": round(avg_ms, 1),
        "total_cost_usd": round(total_cost, 6),
        "total_tokens": total_tokens,
    }
