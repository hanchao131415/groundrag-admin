"""RAG trace inspection API — diagnostic data, no auth required."""

from fastapi import APIRouter, HTTPException, Query

from app.rag.services.traces import get_trace, list_traces, trace_stats
from app.schemas.base import Success

router = APIRouter(tags=["rag-traces"])


@router.get("/rag/traces", summary="List RAG query traces")
async def list_traces_endpoint(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    data = await list_traces(limit=limit, offset=offset)
    return Success(data=data)


@router.get("/rag/traces/stats", summary="Aggregate trace statistics")
async def traces_stats_endpoint():
    data = await trace_stats()
    return Success(data=data)


@router.get("/rag/traces/{trace_id}", summary="Get full trace detail")
async def get_trace_endpoint(trace_id: str):
    trace = await get_trace(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return Success(data=trace)
