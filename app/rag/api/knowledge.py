from fastapi import APIRouter, Query

from app.core.dependency import DependAuth, DependPermission
from app.models import User
from app.rag.schemas.knowledge import (
    KnowledgeBaseCreate,
    KnowledgeBaseRead,
    KnowledgeBaseUpdate,
)
from app.rag.services.knowledge import KnowledgeBaseService
from app.schemas.base import Success


router = APIRouter(dependencies=[DependPermission])


@router.get("", summary="List knowledge bases")
async def list_knowledge_bases(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    current_user: User = DependAuth,
):
    result = await KnowledgeBaseService.list(current_user, page=page, page_size=page_size)
    return Success(data=result.model_dump())


@router.post("", response_model=KnowledgeBaseRead, summary="Create knowledge base")
async def create_knowledge_base(
    data: KnowledgeBaseCreate,
    current_user: User = DependAuth,
) -> KnowledgeBaseRead:
    return await KnowledgeBaseService.create(current_user, data)


@router.get("/{knowledge_base_id}", response_model=KnowledgeBaseRead, summary="Get knowledge base")
async def get_knowledge_base(
    knowledge_base_id: int,
    current_user: User = DependAuth,
) -> KnowledgeBaseRead:
    return await KnowledgeBaseService.detail(current_user, knowledge_base_id)


@router.put("/{knowledge_base_id}", response_model=KnowledgeBaseRead, summary="Update knowledge base")
async def update_knowledge_base(
    knowledge_base_id: int,
    data: KnowledgeBaseUpdate,
    current_user: User = DependAuth,
) -> KnowledgeBaseRead:
    return await KnowledgeBaseService.update(current_user, knowledge_base_id, data)


@router.delete("/{knowledge_base_id}", status_code=204, summary="Delete knowledge base")
async def delete_knowledge_base(
    knowledge_base_id: int,
    current_user: User = DependAuth,
) -> None:
    await KnowledgeBaseService.delete(current_user, knowledge_base_id)
