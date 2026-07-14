import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import DocumentStatus


MAX_DOCUMENT_BYTE_SIZE = 100 * 1024 * 1024
SHA256_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")


def normalize_filename(value: str) -> str:
    value = value.strip()
    if not value or any(ord(character) < 32 for character in value):
        raise ValueError("filename is invalid")
    normalized = value.replace("\\", "/")
    parts = normalized.split("/")
    if any(part == ".." for part in parts):
        raise ValueError("filename traversal is not allowed")
    filename = parts[-1].strip()
    if not filename or filename in {".", ".."}:
        raise ValueError("filename is invalid")
    return filename


class DocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    knowledge_base_id: int = Field(gt=0)
    dept_id: int = Field(gt=0)
    filename: str = Field(min_length=1, max_length=255)
    media_type: str = Field(min_length=1, max_length=128)
    byte_size: int = Field(gt=0, le=MAX_DOCUMENT_BYTE_SIZE)
    sha256: str

    @field_validator("filename")
    @classmethod
    def clean_filename(cls, value: str) -> str:
        return normalize_filename(value)

    @field_validator("media_type")
    @classmethod
    def clean_media_type(cls, value: str) -> str:
        value = value.strip()
        if not value or any(ord(character) < 32 for character in value):
            raise ValueError("media_type is invalid")
        return value

    @field_validator("sha256")
    @classmethod
    def normalize_sha256(cls, value: str) -> str:
        if not SHA256_PATTERN.fullmatch(value):
            raise ValueError("sha256 must be 64 hexadecimal characters")
        return value.lower()


class DocumentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    knowledge_base_id: int | None = Field(default=None, gt=0)
    dept_id: int | None = Field(default=None, gt=0)
    filename: str | None = Field(default=None, min_length=1, max_length=255)
    media_type: str | None = Field(default=None, min_length=1, max_length=128)
    byte_size: int | None = Field(default=None, gt=0, le=MAX_DOCUMENT_BYTE_SIZE)
    sha256: str | None = None

    _filename = field_validator("filename")(lambda value: normalize_filename(value) if value is not None else value)
    _media_type = field_validator("media_type")(
        lambda value: DocumentCreate.clean_media_type(value) if value is not None else value
    )
    _sha256 = field_validator("sha256")(
        lambda value: DocumentCreate.normalize_sha256(value) if value is not None else value
    )


class DocumentRead(BaseModel):
    id: int
    knowledge_base_id: int
    dept_id: int
    filename: str
    storage_key: str
    media_type: str
    byte_size: int
    sha256: str
    status: DocumentStatus
    error_summary: str | None
    created_at: datetime
    updated_at: datetime


class DocumentPage(BaseModel):
    items: list[DocumentRead]
    total: int
    page: int
    page_size: int
