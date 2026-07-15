import hashlib
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from app.core.dependency import DependAuth, DependPermission
from app.models import User
from app.rag.schemas.documents import DocumentCreate, DocumentUpdate
from app.rag.services.documents import DocumentService
from app.schemas.base import Success, SuccessExtra


router = APIRouter(dependencies=[DependPermission])
DATA_DIR = Path("data/docs")


@router.get("", summary="List document metadata")
async def list_documents(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), current_user: User = DependAuth):
    result = await DocumentService.list(current_user, page=page, page_size=page_size)
    return SuccessExtra(data=result.items, total=result.total, page=page, page_size=page_size)


@router.post("", summary="Create document metadata draft")
async def create_document(data: DocumentCreate, current_user: User = DependAuth):
    result = await DocumentService.create(current_user, data)
    return Success(data=result.model_dump())


@router.post("/upload", summary="Upload document file")
async def upload_document(
    file: UploadFile = File(...),
    knowledge_base_id: int = Form(...),
    dept_id: int = Form(...),
    current_user: User = DependAuth,
):
    """Upload file, save to data/docs/{dept}/, compute SHA256, create DB record."""
    if not file.filename:
        raise HTTPException(400, "Filename is required")
    content = await file.read()
    sha256 = hashlib.sha256(content).hexdigest()

    from tortoise import Tortoise
    conn = Tortoise.get_connection("sqlite")
    rows = await conn.execute_query("SELECT name FROM dept WHERE id=? AND is_deleted=0", [dept_id])
    if not rows[1]:
        raise HTTPException(404, "Department not found")
    dept_name = rows[1][0]["name"]

    dept_dir = DATA_DIR / dept_name
    dept_dir.mkdir(parents=True, exist_ok=True)
    (dept_dir / file.filename).write_bytes(content)

    ext = Path(file.filename).suffix.lower()
    mime_map = {".pdf":"application/pdf",".docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document",".xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",".md":"text/markdown",".txt":"text/plain",".csv":"text/csv",".json":"application/json"}
    media_type = mime_map.get(ext, "application/octet-stream")

    data = DocumentCreate(knowledge_base_id=knowledge_base_id, dept_id=dept_id,
        filename=file.filename, media_type=media_type, byte_size=len(content), sha256=sha256)
    result = await DocumentService.create(current_user, data)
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
    await DocumentService.delete(current_user, document_id)
    return Success(msg="Deleted Successfully")
