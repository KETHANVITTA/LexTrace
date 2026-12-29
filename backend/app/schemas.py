from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    role: str
    can_upload: bool = False
    can_share: bool = False
    is_admin: bool = False


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    file_type: str
    document_type: str | None
    counterparty: str | None
    effective_date: str | None
    jurisdiction: str | None
    page_count: int
    status: str = "ready"
    error: str | None = None
    created_at: datetime
    is_owner: bool = False


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    chunk_id: int
    relevance_score: float
    page_number: int | None
    section_header: str | None
    citation: str
    quote: str
    cited: bool


class VerificationOut(BaseModel):
    unsupported_sentences: list[str] = []
    uncited_sentences: list[str] = []
    unverified_quotes: list[str] = []
    ungrounded_numbers: list[str] = []
    invalid_citations: list[int] = []


class FeedbackOut(BaseModel):
    query_id: int
    rating: str
    comment: str | None = None


class QueryOut(BaseModel):
    id: int
    user_query: str
    llm_response: str
    status: str
    confidence_score: float | None
    retrieval_quality: float | None
    latency_ms: int | None
    created_at: datetime
    sources: list[SourceOut]
    verification: VerificationOut = VerificationOut()
    my_feedback: FeedbackOut | None = None


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class ConversationOut(BaseModel):
    id: int
    document_id: int
    title: str | None
    queries: list[QueryOut] = []


class ShareIn(BaseModel):
    email: EmailStr
    access_level: str = "read"


class AccessOut(BaseModel):
    user_id: int
    email: str
    role: str
    access_level: str


class RoleIn(BaseModel):
    role: str


class CompareIn(BaseModel):
    base_id: int
    revised_id: int
    ai_summary: bool = True


class FeedbackIn(BaseModel):
    rating: Literal["helpful", "partially_helpful", "not_helpful"]
    comment: str | None = Field(default=None, max_length=1000)
