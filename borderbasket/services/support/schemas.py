from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse

from .models import (
    SenderType,
    TicketCategory,
    TicketPriority,
    TicketStatus,
)


# ── Ticket Schemas ──


class TicketCreateRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=255)
    category: TicketCategory = TicketCategory.OTHER
    language: str = Field(default="en", max_length=10)


class TicketResponse(BaseModel):
    id: UUID
    user_id: UUID
    subject: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    language: str
    sentiment_score: float | None = None
    assigned_to: UUID | None = None
    resolved_at: datetime | None = None
    satisfaction_rating: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


TicketListResponse = PaginatedResponse[TicketResponse]


# ── Message Schemas ──


class MessageSendRequest(BaseModel):
    content: str = Field(min_length=1, max_length=10000)
    language: str = Field(default="en", max_length=10)


class MessageResponse(BaseModel):
    id: UUID
    ticket_id: UUID
    sender_type: SenderType
    content: str
    language: str
    metadata_json: dict | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Article Schemas ──


class ArticleCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)
    category: str = Field(min_length=1, max_length=100)
    language: str = Field(default="en", max_length=10)
    tags: list[str] | None = None


class ArticleResponse(BaseModel):
    id: UUID
    title: str
    slug: str
    content: str
    category: str
    language: str
    tags: list[str] | None = None
    is_published: bool
    view_count: int
    helpful_count: int
    not_helpful_count: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


ArticleListResponse = PaginatedResponse[ArticleResponse]


class ArticleFeedback(BaseModel):
    helpful: bool


# ── Bot Response Schemas ──


class BotResponseCreate(BaseModel):
    intent: str = Field(min_length=1, max_length=100)
    pattern: str = Field(min_length=1)
    response_template: str = Field(min_length=1)
    language: str = Field(default="en", max_length=10)
    priority: int = Field(default=0, ge=0)


class BotResponseSchema(BaseModel):
    id: UUID
    intent: str
    pattern: str
    response_template: str
    language: str
    priority: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Chatbot Schemas ──


class ChatbotRequest(BaseModel):
    message: str = Field(min_length=1)
    language: str = Field(default="en", max_length=10)


class ChatbotResponse(BaseModel):
    reply: str
    confidence: float
    intent: str
    suggested_articles: list[ArticleResponse]


class SentimentResult(BaseModel):
    score: float
    label: str
