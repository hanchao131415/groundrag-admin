from fastapi import APIRouter
from tortoise import connections

from app.rag.services.rag_runtime import rag_runtime
from app.schemas.base import Fail, Success


health_router = APIRouter()


async def database_ready() -> bool:
    connection = connections.get("sqlite")
    await connection.execute_query("SELECT 1")
    return True


@health_router.get("/live")
async def live():
    return Success(data={"status": "alive"})


@health_router.get("/ready")
async def ready():
    try:
        db_ready = await database_ready()
    except Exception:
        db_ready = False

    rag_status = rag_runtime.status

    if not db_ready:
        return Fail(code=503, msg="Service Unavailable", data={"database": "unavailable", "rag": rag_status.__dict__})
    return Success(data={"database": "ready", "rag": rag_status.__dict__})
