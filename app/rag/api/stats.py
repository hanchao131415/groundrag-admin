"""Admin dashboard statistics API."""

from fastapi import APIRouter

from app.core.dependency import DependPermission
from app.rag.services.stats import dashboard

router = APIRouter(dependencies=[DependPermission], tags=["rag-stats"])


@router.get("/rag/stats/dashboard", summary="Admin dashboard with all metrics")
async def dashboard_endpoint():
    """Returns operational metrics, latency breakdown, evaluation metrics, and daily trend."""
    return await dashboard()
