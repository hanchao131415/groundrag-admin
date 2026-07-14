"""RAG trace inspection API."""

from fastapi import APIRouter, HTTPException, Query

from app.core.dependency import DependPermission
from app.rag.services.traces import get_trace, list_traces, trace_stats

router = APIRouter(dependencies=[DependPermission], tags=["rag-traces"])


@router.get("/rag/traces", summary="List RAG query traces")
async def list_traces_endpoint(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return list_traces(limit=limit, offset=offset)


@router.get("/rag/traces/stats", summary="Aggregate trace statistics")
async def traces_stats_endpoint():
    return trace_stats()


@router.get("/rag/traces/{trace_id}", summary="Get full trace detail")
async def get_trace_endpoint(trace_id: str):
    trace = get_trace(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace
