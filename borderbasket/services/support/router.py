import math
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

from . import service
from .models import SenderType, TicketCategory, TicketStatus
from .schemas import (
    ArticleCreateRequest,
    ArticleFeedback,
    ArticleListResponse,
    ArticleResponse,
    BotResponseCreate,
    BotResponseSchema,
    ChatbotRequest,
    ChatbotResponse,
    MessageResponse,
    MessageSendRequest,
    SentimentResult,
    TicketCreateRequest,
    TicketListResponse,
    TicketResponse,
)

router = APIRouter()


# ── Tickets ──


@router.post("/tickets", response_model=TicketResponse, status_code=201)
async def create_ticket(
    payload: TicketCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = await service.create_ticket(db, current_user.id, payload)
    return ticket


@router.get("/tickets/me", response_model=TicketListResponse)
async def list_my_tickets(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_user_tickets(db, current_user.id, page, size)
    return TicketListResponse(
        items=[TicketResponse.model_validate(t) for t in items],
        total=total,
        page=page,
        size=size,
        pages=max(1, math.ceil(total / size)),
    )


@router.get("/tickets", response_model=TicketListResponse)
async def list_all_tickets(
    status_filter: TicketStatus | None = Query(default=None, alias="status"),
    category_filter: TicketCategory | None = Query(default=None, alias="category"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_all_tickets(
        db, page, size, status_filter, category_filter
    )
    return TicketListResponse(
        items=[TicketResponse.model_validate(t) for t in items],
        total=total,
        page=page,
        size=size,
        pages=max(1, math.ceil(total / size)),
    )


@router.get("/tickets/{ticket_id}", response_model=TicketResponse)
async def get_ticket(
    ticket_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = await service.get_ticket(db, ticket_id)
    return ticket


# ── Messages ──


@router.post(
    "/tickets/{ticket_id}/messages",
    response_model=MessageResponse,
    status_code=201,
)
async def send_message(
    ticket_id: UUID,
    payload: MessageSendRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    message = await service.send_message(
        db, ticket_id, SenderType.USER, payload.content, payload.language
    )
    return message


@router.get("/tickets/{ticket_id}/messages", response_model=list[MessageResponse])
async def get_messages(
    ticket_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_messages(db, ticket_id)


# ── Chatbot ──


@router.post("/tickets/{ticket_id}/chat", response_model=ChatbotResponse)
async def chatbot_reply(
    ticket_id: UUID,
    payload: ChatbotRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.chatbot_reply(
        db, ticket_id, payload.message, payload.language
    )


# ── Ticket Actions ──


@router.post("/tickets/{ticket_id}/escalate", response_model=TicketResponse)
async def escalate_ticket(
    ticket_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = await service.escalate_ticket(db, ticket_id)
    return ticket


@router.post("/tickets/{ticket_id}/resolve", response_model=TicketResponse)
async def resolve_ticket(
    ticket_id: UUID,
    satisfaction_rating: int | None = Query(default=None, ge=1, le=5),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = await service.resolve_ticket(db, ticket_id, satisfaction_rating)
    return ticket


# ── Knowledge Articles ──


@router.post("/articles", response_model=ArticleResponse, status_code=201)
async def create_article(
    payload: ArticleCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    article = await service.create_article(db, payload)
    return article


@router.get("/articles", response_model=ArticleListResponse)
async def list_articles(
    category: str | None = Query(default=None),
    language: str = Query(default="en"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_articles(db, category, language, page, size)
    return ArticleListResponse(
        items=[ArticleResponse.model_validate(a) for a in items],
        total=total,
        page=page,
        size=size,
        pages=max(1, math.ceil(total / size)),
    )


@router.get("/articles/search", response_model=list[ArticleResponse])
async def search_articles(
    q: str = Query(min_length=1),
    language: str = Query(default="en"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    articles = await service.search_articles(db, q, language)
    return [ArticleResponse.model_validate(a) for a in articles]


@router.get("/articles/{article_id}", response_model=ArticleResponse)
async def get_article(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    article = await service.get_article(db, article_id)
    return article


@router.post("/articles/{article_id}/feedback", response_model=ArticleResponse)
async def submit_article_feedback(
    article_id: UUID,
    payload: ArticleFeedback,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    article = await service.article_feedback(db, article_id, payload.helpful)
    return article


# ── Bot Responses ──


@router.post("/bot-responses", response_model=BotResponseSchema, status_code=201)
async def create_bot_response(
    payload: BotResponseCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    bot_resp = await service.create_bot_response(db, payload)
    return bot_resp


@router.get("/bot-responses", response_model=list[BotResponseSchema])
async def list_bot_responses(
    language: str = Query(default="en"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.list_bot_responses(db, language)
