import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from tortoise import Tortoise

from app.core.exceptions import SettingNotFound
from app.core.init_app import (
    init_data,
    make_middlewares,
    register_exceptions,
    register_routers,
)

try:
    from app.settings.config import settings
except ImportError:
    raise SettingNotFound("Can not import settings")

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_data()

    # Start RAG initialization in background — non-blocking.
    # Admin endpoints work immediately; RAG becomes ready later.
    async def _init_rag():
        try:
            from app.rag.services.rag_runtime import rag_runtime
            await rag_runtime.initialize()
            if rag_runtime.is_ready:
                logger.info("RAG runtime ready — index loaded, retrieval available")
            else:
                logger.warning("RAG runtime not ready: %s", rag_runtime.status.errors)
        except Exception as exc:
            logger.warning("RAG initialization skipped: %s", exc)

    rag_task = asyncio.create_task(_init_rag(), name="rag-warmup")
    rag_task.add_done_callback(
        lambda task: logger.warning("RAG warmup failed: %s", task.exception())
        if not task.cancelled() and task.exception()
        else None
    )

    try:
        yield
    finally:
        if not rag_task.done():
            rag_task.cancel()
            await asyncio.gather(rag_task, return_exceptions=True)
    await Tortoise.close_connections()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_TITLE,
        description=settings.APP_DESCRIPTION,
        version=settings.VERSION,
        openapi_url="/openapi.json",
        middleware=make_middlewares(),
        lifespan=lifespan,
    )
    register_exceptions(app)
    register_routers(app, prefix="/api")
    return app


app = create_app()
