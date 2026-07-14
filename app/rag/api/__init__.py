from .documents import router as document_router
from .knowledge import router as knowledge_router
from .status import router as status_router

__all__ = ["document_router", "knowledge_router", "status_router"]
