from fastapi import APIRouter
from tortoise import connections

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
        is_ready = await database_ready()
    except Exception:
        is_ready = False

    if not is_ready:
        return Fail(code=503, msg="Service Unavailable", data={"database": "unavailable"})
    return Success(data={"database": "ready"})
