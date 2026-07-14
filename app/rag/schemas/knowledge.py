from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class KnowledgeBaseWrite(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    department_ids: list[int] = Field(min_length=1)

    @field_validator("department_ids")
    @classmethod
    def require_unique_departments(cls, value: list[int]) -> list[int]:
        if len(value) != len(set(value)):
            raise ValueError("department_ids must be unique")
        return value


class KnowledgeBaseCreate(KnowledgeBaseWrite):
    pass


class KnowledgeBaseUpdate(KnowledgeBaseWrite):
    pass


class KnowledgeBaseRead(BaseModel):
    id: int
    name: str
    description: str | None
    is_enabled: bool
    department_ids: list[int]
    created_at: datetime
    updated_at: datetime


class KnowledgeBasePage(BaseModel):
    items: list[KnowledgeBaseRead]
    total: int
    page: int
    page_size: int
