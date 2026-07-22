from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from app.core.dependency import DependAuth, DependPermission
from app.models import User
from app.rag.modules.config import RAGConfig
from app.rag.schemas.documents import DocumentCreate, DocumentUpdate
from app.rag.services.documents import DocumentService
from app.schemas.base import Success, SuccessExtra


router = APIRouter(dependencies=[DependPermission])
DATA_DIR = Path(RAGConfig().data_path)


@router.get("", summary="List document metadata")
async def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    filename: str | None = Query(default=None, max_length=255),
    current_user: User = DependAuth,
):
    result = await DocumentService.list(current_user, page=page, page_size=page_size, filename=filename)
    return SuccessExtra(data=result.items, total=result.total, page=page, page_size=page_size)


@router.post("", summary="Create document metadata draft")
async def create_document(data: DocumentCreate, current_user: User = DependAuth):
    result = await DocumentService.create(current_user, data)
    return Success(data=result.model_dump())


@router.post("/upload", summary="Upload document file")
async def upload_document(
    file: UploadFile = File(...),
    dept_id: int = Form(...),
    current_user: User = DependAuth,
):
    """Upload file, save to data/docs/{dept}/, compute SHA256, create DB record."""
    if not file.filename:
        raise HTTPException(400, "Filename is required")
    content = await file.read()
    ext = Path(file.filename).suffix.lower()
    mime_map = {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".md": "text/markdown",
        ".txt": "text/plain",
        ".csv": "text/csv",
        ".json": "application/json",
    }
    media_type = mime_map.get(ext, "application/octet-stream")
    result = await DocumentService.upload(
        current_user,
        dept_id=dept_id,
        filename=file.filename,
        media_type=media_type,
        content=content,
        data_dir=DATA_DIR,
    )
    return Success(data=result.model_dump())


@router.get("/{document_id}", summary="Get document metadata")
async def get_document(document_id: int, current_user: User = DependAuth):
    result = await DocumentService.detail(current_user, document_id)
    return Success(data=result.model_dump())


@router.put("/{document_id}", summary="Update document metadata draft")
async def update_document(document_id: int, data: DocumentUpdate, current_user: User = DependAuth):
    result = await DocumentService.update(current_user, document_id, data)
    return Success(data=result.model_dump())


@router.delete("/{document_id}", summary="Delete document metadata")
async def delete_document(document_id: int, current_user: User = DependAuth) -> None:
    await DocumentService.delete(current_user, document_id, data_dir=DATA_DIR)
    return Success(msg="Deleted Successfully")
