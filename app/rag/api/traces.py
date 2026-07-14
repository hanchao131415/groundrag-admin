"""RAG trace inspection API — diagnostic data, no auth required."""

from fastapi import APIRouter, HTTPException, Query

from app.rag.services.traces import get_trace, list_traces, trace_stats

router = APIRouter(tags=["rag-traces"])


@router.get("/rag/traces", summary="List RAG query traces")
async def list_traces_endpoint(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return await list_traces(limit=limit, offset=offset)


@router.get("/rag/traces/stats", summary="Aggregate trace statistics")
async def traces_stats_endpoint():
    return await trace_stats()


@router.get("/rag/traces/{trace_id}", summary="Get full trace detail")
async def get_trace_endpoint(trace_id: str):
    trace = await get_trace(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace
