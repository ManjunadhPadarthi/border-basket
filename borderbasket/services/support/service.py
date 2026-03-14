import logging
import re
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import AuditAction, audit
from shared.events.kafka import get_producer
from shared.schemas.events import SupportTicketEvent

from .models import (
    BotResponse,
    KnowledgeArticle,
    SenderType,
    SupportTicket,
    TicketCategory,
    TicketMessage,
    TicketPriority,
    TicketStatus,
)
from .schemas import (
    ArticleCreateRequest,
    ArticleResponse,
    BotResponseCreate,
    ChatbotResponse,
    SentimentResult,
    TicketCreateRequest,
    TicketResponse,
)

logger = logging.getLogger(__name__)

POSITIVE_WORDS = {
    "good", "great", "excellent", "amazing", "wonderful", "fantastic",
    "helpful", "thanks", "thank", "love", "awesome", "happy", "pleased",
    "satisfied", "perfect", "nice", "best", "easy", "quick", "fast",
}

NEGATIVE_WORDS = {
    "bad", "terrible", "awful", "horrible", "worst", "hate", "angry",
    "frustrated", "annoyed", "slow", "broken", "useless", "problem",
    "issue", "bug", "error", "fail", "failed", "scam", "fraud", "stolen",
    "missing", "wrong", "never", "disappointing", "poor", "unacceptable",
}

CATEGORY_KEYWORDS: dict[TicketCategory, set[str]] = {
    TicketCategory.ORDER_STATUS: {
        "order", "delivery", "shipping", "tracking", "package", "shipment",
        "arrived", "transit", "where", "status",
    },
    TicketCategory.KYC: {
        "kyc", "verification", "identity", "verify", "passport", "document",
        "id", "selfie",
    },
    TicketCategory.PAYMENT: {
        "payment", "pay", "charge", "charged", "transaction", "card",
        "wallet", "money", "transfer", "billing",
    },
    TicketCategory.REFUND: {
        "refund", "return", "reimburse", "money back", "cashback",
        "reimbursement",
    },
    TicketCategory.HOW_TO: {
        "how", "tutorial", "guide", "help", "steps", "instructions",
        "setup", "configure",
    },
    TicketCategory.PROHIBITED_ITEMS: {
        "prohibited", "banned", "restricted", "illegal", "customs",
        "contraband", "allowed",
    },
    TicketCategory.ACCOUNT: {
        "account", "login", "password", "email", "profile", "settings",
        "deactivate", "delete", "suspend",
    },
    TicketCategory.DISPUTE: {
        "dispute", "claim", "complain", "complaint", "escalate",
        "resolve", "mediator",
    },
}

ESCALATION_CONFIDENCE_THRESHOLD = 0.5


# ── Ticket Operations ──


async def create_ticket(
    db: AsyncSession,
    user_id: uuid.UUID,
    payload: TicketCreateRequest,
) -> SupportTicket:
    category = auto_categorize(payload.subject, "")
    if payload.category != TicketCategory.OTHER:
        category = payload.category

    priority = _infer_priority(payload.subject)

    ticket = SupportTicket(
        user_id=user_id,
        subject=payload.subject,
        category=category,
        priority=priority,
        status=TicketStatus.OPEN,
        language=payload.language,
    )
    db.add(ticket)
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "support-events",
            SupportTicketEvent(
                timestamp=datetime.now(timezone.utc),
                ticket_id=ticket.id,
                user_id=user_id,
                category=category.value,
                priority=priority.value,
            ),
        )
    except Exception:
        logger.exception("Failed to publish SupportTicketEvent")

    await audit(
        db,
        action=AuditAction.SUPPORT_TICKET_CREATED,
        user_id=user_id,
        resource_type="ticket",
        resource_id=ticket.id,
        detail=f"subject={ticket.subject}",
    )
    return ticket


async def get_ticket(
    db: AsyncSession,
    ticket_id: uuid.UUID,
) -> SupportTicket:
    return await _get_ticket_or_404(db, ticket_id)


async def list_user_tickets(
    db: AsyncSession,
    user_id: uuid.UUID,
    page: int = 1,
    size: int = 20,
) -> tuple[list[SupportTicket], int]:
    offset = (page - 1) * size

    count_q = (
        select(func.count())
        .select_from(SupportTicket)
        .where(SupportTicket.user_id == user_id)
    )
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(SupportTicket)
        .where(SupportTicket.user_id == user_id)
        .order_by(SupportTicket.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()
    return list(rows), total


async def list_all_tickets(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    status_filter: TicketStatus | None = None,
    category_filter: TicketCategory | None = None,
) -> tuple[list[SupportTicket], int]:
    offset = (page - 1) * size

    base = select(SupportTicket)
    count_base = select(func.count()).select_from(SupportTicket)

    if status_filter is not None:
        base = base.where(SupportTicket.status == status_filter)
        count_base = count_base.where(SupportTicket.status == status_filter)

    if category_filter is not None:
        base = base.where(SupportTicket.category == category_filter)
        count_base = count_base.where(SupportTicket.category == category_filter)

    total = (await db.execute(count_base)).scalar() or 0

    rows_q = base.order_by(SupportTicket.created_at.desc()).offset(offset).limit(size)
    rows = (await db.execute(rows_q)).scalars().all()
    return list(rows), total


# ── Message Operations ──


async def send_message(
    db: AsyncSession,
    ticket_id: uuid.UUID,
    sender_type: SenderType,
    content: str,
    language: str = "en",
) -> TicketMessage:
    await _get_ticket_or_404(db, ticket_id)

    message = TicketMessage(
        ticket_id=ticket_id,
        sender_type=sender_type,
        content=content,
        language=language,
    )
    db.add(message)
    await db.flush()
    return message


async def get_messages(
    db: AsyncSession,
    ticket_id: uuid.UUID,
) -> list[TicketMessage]:
    await _get_ticket_or_404(db, ticket_id)
    result = await db.execute(
        select(TicketMessage)
        .where(TicketMessage.ticket_id == ticket_id)
        .order_by(TicketMessage.created_at.asc())
    )
    return list(result.scalars().all())


# ── Chatbot ──


async def chatbot_reply(
    db: AsyncSession,
    ticket_id: uuid.UUID,
    user_message: str,
    language: str = "en",
) -> ChatbotResponse:
    ticket = await _get_ticket_or_404(db, ticket_id)

    await send_message(db, ticket_id, SenderType.USER, user_message, language)

    if ticket.status == TicketStatus.OPEN:
        ticket.status = TicketStatus.BOT_HANDLING
        await db.flush()

    sentiment = analyze_sentiment(user_message)
    ticket.sentiment_score = sentiment.score
    await db.flush()

    best_match, confidence, intent = await _match_bot_response(
        db, user_message, language
    )

    suggested = await search_articles(db, user_message, language, limit=3)

    if best_match:
        reply_text = best_match.response_template
    elif suggested:
        reply_text = (
            "I found some articles that might help. "
            "Please check the suggested articles below."
        )
        intent = "article_suggestion"
        confidence = 0.4
    else:
        reply_text = (
            "I'm sorry, I wasn't able to find a specific answer. "
            "Let me connect you with a support agent."
        )
        intent = "unknown"
        confidence = 0.0

    if confidence < ESCALATION_CONFIDENCE_THRESHOLD:
        ticket.status = TicketStatus.ESCALATED
        await db.flush()
        if confidence > 0.0:
            reply_text += " I've also escalated this to a human agent for further help."
        else:
            reply_text = (
                "I'm sorry, I wasn't able to find a specific answer. "
                "I've escalated this to a human agent who will assist you shortly."
            )

    await send_message(
        db,
        ticket_id,
        SenderType.BOT,
        reply_text,
        language,
    )

    article_schemas = [ArticleResponse.model_validate(a) for a in suggested]

    return ChatbotResponse(
        reply=reply_text,
        confidence=confidence,
        intent=intent,
        suggested_articles=article_schemas,
    )


# ── Sentiment Analysis (rule-based) ──


def analyze_sentiment(text: str) -> SentimentResult:
    words = set(re.findall(r"\w+", text.lower()))
    pos = len(words & POSITIVE_WORDS)
    neg = len(words & NEGATIVE_WORDS)
    total = pos + neg

    if total == 0:
        score = 0.0
    else:
        score = round((pos - neg) / total, 2)

    score = max(-1.0, min(1.0, score))

    if score > 0.2:
        label = "positive"
    elif score < -0.2:
        label = "negative"
    else:
        label = "neutral"

    return SentimentResult(score=score, label=label)


# ── Auto-categorization ──


def auto_categorize(subject: str, content: str) -> TicketCategory:
    combined = f"{subject} {content}".lower()
    words = set(re.findall(r"\w+", combined))

    best_category = TicketCategory.OTHER
    best_score = 0

    for category, keywords in CATEGORY_KEYWORDS.items():
        overlap = len(words & keywords)
        if overlap > best_score:
            best_score = overlap
            best_category = category

    return best_category


# ── Ticket State Transitions ──


async def escalate_ticket(
    db: AsyncSession,
    ticket_id: uuid.UUID,
) -> SupportTicket:
    ticket = await _get_ticket_or_404(db, ticket_id)

    if ticket.status in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot escalate a ticket in status {ticket.status.value}.",
        )

    ticket.status = TicketStatus.ESCALATED
    await db.flush()
    return ticket


async def resolve_ticket(
    db: AsyncSession,
    ticket_id: uuid.UUID,
    satisfaction_rating: int | None = None,
) -> SupportTicket:
    ticket = await _get_ticket_or_404(db, ticket_id)

    if ticket.status in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ticket is already {ticket.status.value}.",
        )

    if satisfaction_rating is not None and not (1 <= satisfaction_rating <= 5):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Satisfaction rating must be between 1 and 5.",
        )

    ticket.status = TicketStatus.RESOLVED
    ticket.resolved_at = datetime.now(timezone.utc)
    ticket.satisfaction_rating = satisfaction_rating
    await db.flush()

    await audit(
        db,
        action=AuditAction.SUPPORT_TICKET_RESOLVED,
        user_id=ticket.user_id,
        resource_type="ticket",
        resource_id=ticket.id,
    )
    return ticket


# ── Knowledge Articles ──


async def create_article(
    db: AsyncSession,
    payload: ArticleCreateRequest,
) -> KnowledgeArticle:
    slug = _slugify(payload.title)

    existing = await db.execute(
        select(KnowledgeArticle).where(KnowledgeArticle.slug == slug)
    )
    if existing.scalar_one_or_none() is not None:
        slug = f"{slug}-{uuid.uuid4().hex[:8]}"

    article = KnowledgeArticle(
        title=payload.title,
        slug=slug,
        content=payload.content,
        category=payload.category,
        language=payload.language,
        tags=payload.tags,
        is_published=True,
    )
    db.add(article)
    await db.flush()
    return article


async def get_article(
    db: AsyncSession,
    article_id: uuid.UUID,
) -> KnowledgeArticle:
    result = await db.execute(
        select(KnowledgeArticle).where(KnowledgeArticle.id == article_id)
    )
    article = result.scalar_one_or_none()
    if article is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Article not found.",
        )
    article.view_count += 1
    await db.flush()
    return article


async def list_articles(
    db: AsyncSession,
    category: str | None = None,
    language: str = "en",
    page: int = 1,
    size: int = 20,
) -> tuple[list[KnowledgeArticle], int]:
    offset = (page - 1) * size

    base = select(KnowledgeArticle).where(
        KnowledgeArticle.is_published.is_(True),
        KnowledgeArticle.language == language,
    )
    count_base = (
        select(func.count())
        .select_from(KnowledgeArticle)
        .where(
            KnowledgeArticle.is_published.is_(True),
            KnowledgeArticle.language == language,
        )
    )

    if category is not None:
        base = base.where(KnowledgeArticle.category == category)
        count_base = count_base.where(KnowledgeArticle.category == category)

    total = (await db.execute(count_base)).scalar() or 0

    rows_q = (
        base.order_by(KnowledgeArticle.created_at.desc()).offset(offset).limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()
    return list(rows), total


async def search_articles(
    db: AsyncSession,
    query: str,
    language: str = "en",
    limit: int = 10,
) -> list[KnowledgeArticle]:
    keywords = [w.strip() for w in query.lower().split() if len(w.strip()) > 2]
    if not keywords:
        return []

    conditions = []
    for kw in keywords:
        pattern = f"%{kw}%"
        conditions.append(KnowledgeArticle.title.ilike(pattern))
        conditions.append(KnowledgeArticle.content.ilike(pattern))

    result = await db.execute(
        select(KnowledgeArticle)
        .where(
            KnowledgeArticle.is_published.is_(True),
            KnowledgeArticle.language == language,
            or_(*conditions),
        )
        .order_by(KnowledgeArticle.helpful_count.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def article_feedback(
    db: AsyncSession,
    article_id: uuid.UUID,
    helpful: bool,
) -> KnowledgeArticle:
    result = await db.execute(
        select(KnowledgeArticle).where(KnowledgeArticle.id == article_id)
    )
    article = result.scalar_one_or_none()
    if article is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Article not found.",
        )

    if helpful:
        article.helpful_count += 1
    else:
        article.not_helpful_count += 1

    await db.flush()
    return article


# ── Bot Responses ──


async def create_bot_response(
    db: AsyncSession,
    payload: BotResponseCreate,
) -> BotResponse:
    bot_resp = BotResponse(
        intent=payload.intent,
        pattern=payload.pattern,
        response_template=payload.response_template,
        language=payload.language,
        priority=payload.priority,
        is_active=True,
    )
    db.add(bot_resp)
    await db.flush()
    return bot_resp


async def list_bot_responses(
    db: AsyncSession,
    language: str = "en",
) -> list[BotResponse]:
    result = await db.execute(
        select(BotResponse)
        .where(BotResponse.is_active.is_(True), BotResponse.language == language)
        .order_by(BotResponse.priority.desc())
    )
    return list(result.scalars().all())


# ── Internal Helpers ──


async def _match_bot_response(
    db: AsyncSession,
    user_message: str,
    language: str,
) -> tuple[BotResponse | None, float, str]:
    """Match user message against active bot response patterns.
    Returns (best_match, confidence, intent).
    """
    responses = await list_bot_responses(db, language)
    msg_lower = user_message.lower()
    best: BotResponse | None = None
    best_confidence = 0.0

    for resp in responses:
        try:
            if re.search(resp.pattern, msg_lower, re.IGNORECASE):
                pattern_words = set(re.findall(r"\w+", resp.pattern.lower()))
                msg_words = set(re.findall(r"\w+", msg_lower))
                if pattern_words:
                    overlap = len(pattern_words & msg_words) / len(pattern_words)
                else:
                    overlap = 0.5
                confidence = min(1.0, 0.5 + overlap * 0.5)
                if confidence > best_confidence:
                    best_confidence = confidence
                    best = resp
        except re.error:
            if resp.pattern.lower() in msg_lower:
                confidence = 0.6
                if confidence > best_confidence:
                    best_confidence = confidence
                    best = resp

    intent = best.intent if best else "unknown"
    return best, best_confidence, intent


async def _get_ticket_or_404(
    db: AsyncSession,
    ticket_id: uuid.UUID,
) -> SupportTicket:
    result = await db.execute(
        select(SupportTicket).where(SupportTicket.id == ticket_id)
    )
    ticket = result.scalar_one_or_none()
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support ticket not found.",
        )
    return ticket


def _infer_priority(subject: str) -> TicketPriority:
    lower = subject.lower()
    urgent_keywords = {"urgent", "emergency", "asap", "immediately", "critical"}
    high_keywords = {"important", "serious", "major", "blocked", "stuck"}

    words = set(re.findall(r"\w+", lower))
    if words & urgent_keywords:
        return TicketPriority.URGENT
    if words & high_keywords:
        return TicketPriority.HIGH
    return TicketPriority.MEDIUM


def _slugify(text: str) -> str:
    slug = text.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    return slug[:500]
