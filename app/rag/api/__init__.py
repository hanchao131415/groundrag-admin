from .documents import router as document_router
from .knowledge import router as knowledge_router
from .search import router as search_router
from .status import router as status_router
from .indexing import router as indexing_router
from .stats import router as stats_router
from .traces import router as traces_router

__all__ = ["document_router", "indexing_router", "knowledge_router", "search_router", "status_router", "stats_router", "traces_router"]
