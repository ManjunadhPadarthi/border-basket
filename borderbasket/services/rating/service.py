import logging
import math
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import AuditAction, audit

from services.rating.models import Rating
from services.rating.schemas import (
    RatingCreateRequest,
    RatingListResponse,
    RatingResponse,
    UserRatingSummary,
)
from services.user.models import User
from shared.events.kafka import get_producer
from shared.schemas.events import RatingSubmittedEvent, TrustScoreChangedEvent

logger = logging.getLogger(__name__)


def _compute_trust_delta(stars: int) -> int:
    """Base +2 for completing a transaction; +1 for positive (4-5), -2 for negative (1-2)."""
    delta = 2
    if stars >= 4:
        delta += 1
    elif stars <= 2:
        delta -= 2
    return delta


def _build_rating_response(rating: Rating, reviewer_name: str) -> RatingResponse:
    return RatingResponse(
        id=rating.id,
        reviewer_id=rating.reviewer_id,
        reviewee_id=rating.reviewee_id,
        transaction_id=rating.transaction_id,
        stars=rating.stars,
        review_text=rating.review_text,
        is_visible=rating.is_visible,
        reviewer_name=reviewer_name,
        created_at=rating.created_at,
        updated_at=rating.updated_at,
    )


async def create_rating(
    db: AsyncSession,
    reviewer_id: UUID,
    payload: RatingCreateRequest,
) -> RatingResponse:
    if payload.stars < 1 or payload.stars > 5:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Stars must be between 1 and 5",
        )

    if reviewer_id == payload.reviewee_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot rate yourself",
        )

    existing = await db.scalar(
        select(Rating).where(
            Rating.reviewer_id == reviewer_id,
            Rating.transaction_id == payload.transaction_id,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already rated this transaction",
        )

    reviewer = await db.get(User, reviewer_id)
    if not reviewer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reviewer not found",
        )

    rating = Rating(
        reviewer_id=reviewer_id,
        reviewee_id=payload.reviewee_id,
        transaction_id=payload.transaction_id,
        stars=payload.stars,
        review_text=payload.review_text,
    )
    db.add(rating)
    await db.flush()
    await db.refresh(rating)

    producer = await get_producer()
    now = datetime.now(timezone.utc)

    await producer.publish(
        "rating-events",
        RatingSubmittedEvent(
            timestamp=now,
            rating_id=rating.id,
            reviewer_id=rating.reviewer_id,
            reviewee_id=rating.reviewee_id,
            stars=rating.stars,
        ),
    )

    reviewee = await db.get(User, payload.reviewee_id)
    if reviewee:
        delta = _compute_trust_delta(payload.stars)
        old_score = reviewee.trust_score
        new_score = max(0, old_score + delta)
        reviewee.trust_score = new_score
        await db.flush()

        await producer.publish(
            "rating-events",
            TrustScoreChangedEvent(
                timestamp=now,
                source_service="rating",
                user_id=payload.reviewee_id,
                old_score=old_score,
                new_score=new_score,
                tier=reviewee.trust_tier.value,
            ),
        )

    await audit(
        db,
        action=AuditAction.RATING_SUBMITTED,
        user_id=reviewer_id,
        resource_type="rating",
        resource_id=rating.id,
        detail=f"score={payload.stars}, target={payload.reviewee_id}",
    )
    return _build_rating_response(rating, reviewer.full_name)


async def get_rating_by_id(db: AsyncSession, rating_id: UUID) -> RatingResponse:
    result = await db.execute(
        select(Rating, User.full_name)
        .join(User, Rating.reviewer_id == User.id)
        .where(Rating.id == rating_id)
    )
    row = result.first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Rating not found",
        )
    rating, reviewer_name = row
    return _build_rating_response(rating, reviewer_name)


async def get_ratings_for_user(
    db: AsyncSession,
    user_id: UUID,
    page: int,
    size: int,
) -> RatingListResponse:
    base = (
        select(Rating, User.full_name)
        .join(User, Rating.reviewer_id == User.id)
        .where(Rating.reviewee_id == user_id, Rating.is_visible.is_(True))
    )

    total_result = await db.execute(
        select(func.count()).select_from(
            base.with_only_columns(Rating.id).subquery()
        )
    )
    total = total_result.scalar_one()

    offset = (page - 1) * size
    rows = await db.execute(
        base.order_by(Rating.created_at.desc()).offset(offset).limit(size)
    )
    items = [_build_rating_response(r, name) for r, name in rows.all()]

    return RatingListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if size else 0,
    )


async def get_ratings_for_transaction(
    db: AsyncSession,
    transaction_id: UUID,
) -> list[RatingResponse]:
    result = await db.execute(
        select(Rating, User.full_name)
        .join(User, Rating.reviewer_id == User.id)
        .where(Rating.transaction_id == transaction_id)
        .order_by(Rating.created_at.asc())
    )
    return [_build_rating_response(r, name) for r, name in result.all()]


async def get_user_rating_summary(
    db: AsyncSession,
    user_id: UUID,
) -> UserRatingSummary:
    agg_result = await db.execute(
        select(func.avg(Rating.stars), func.count(Rating.id)).where(
            Rating.reviewee_id == user_id,
            Rating.is_visible.is_(True),
        )
    )
    avg_stars, total = agg_result.one()

    dist_result = await db.execute(
        select(Rating.stars, func.count(Rating.id))
        .where(Rating.reviewee_id == user_id, Rating.is_visible.is_(True))
        .group_by(Rating.stars)
    )
    star_distribution = {i: 0 for i in range(1, 6)}
    for star_val, cnt in dist_result.all():
        star_distribution[star_val] = cnt

    return UserRatingSummary(
        user_id=user_id,
        average_stars=round(float(avg_stars), 2) if avg_stars else 0.0,
        total_ratings=total,
        star_distribution=star_distribution,
    )


async def can_rate(
    db: AsyncSession,
    reviewer_id: UUID,
    transaction_id: UUID,
) -> bool:
    existing = await db.scalar(
        select(Rating).where(
            Rating.reviewer_id == reviewer_id,
            Rating.transaction_id == transaction_id,
        )
    )
    return existing is None
