from fastapi import APIRouter, Query

from app.core.dependency import DependAuth, DependPermission
from app.models import User
from app.rag.schemas.documents import DocumentCreate, DocumentPage, DocumentRead, DocumentUpdate
from app.rag.services.documents import DocumentService


router = APIRouter(dependencies=[DependPermission])


@router.get("", response_model=DocumentPage, summary="List document metadata")
async def list_documents(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), current_user: User = DependAuth) -> DocumentPage:
    return await DocumentService.list(current_user, page=page, page_size=page_size)


@router.post("", response_model=DocumentRead, summary="Create document metadata draft")
async def create_document(data: DocumentCreate, current_user: User = DependAuth) -> DocumentRead:
    return await DocumentService.create(current_user, data)


@router.get("/{document_id}", response_model=DocumentRead, summary="Get document metadata")
async def get_document(document_id: int, current_user: User = DependAuth) -> DocumentRead:
    return await DocumentService.detail(current_user, document_id)


@router.put("/{document_id}", response_model=DocumentRead, summary="Update document metadata draft")
async def update_document(document_id: int, data: DocumentUpdate, current_user: User = DependAuth) -> DocumentRead:
    return await DocumentService.update(current_user, document_id, data)


@router.delete("/{document_id}", status_code=204, summary="Delete document metadata")
async def delete_document(document_id: int, current_user: User = DependAuth) -> None:
    await DocumentService.delete(current_user, document_id)
