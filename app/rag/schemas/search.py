"""Search and chat request/response schemas."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000, description="Search query")
    top_k: int = Field(default=5, ge=1, le=20, description="Number of results")


class SearchResult(BaseModel):
    content: str
    source: str
    score: Optional[float] = None
    department: str = ""


class SearchResponse(BaseModel):
    query: str
    results: List[SearchResult]
    total: int


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000, description="Question to ask")
    top_k: int = Field(default=3, ge=1, le=10, description="Number of source documents")


class ChatSource(BaseModel):
    content: str = Field(..., max_length=500)
    source: str
    score: Optional[float] = None


class ChatResponse(BaseModel):
    answer: str
    sources: List[ChatSource]
    trace_id: str = ""
