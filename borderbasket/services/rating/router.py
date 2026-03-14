from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from services.rating.schemas import (
    RatingCreateRequest,
    RatingListResponse,
    RatingResponse,
    UserRatingSummary,
)
from services.rating.service import (
    can_rate,
    create_rating,
    get_rating_by_id,
    get_ratings_for_transaction,
    get_ratings_for_user,
    get_user_rating_summary,
)
from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

router = APIRouter()


@router.post("/", response_model=RatingResponse, status_code=201)
async def submit_rating(
    payload: RatingCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RatingResponse:
    return await create_rating(db, current_user.id, payload)


@router.get("/user/{user_id}", response_model=RatingListResponse)
async def list_user_ratings(
    user_id: UUID,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> RatingListResponse:
    return await get_ratings_for_user(db, user_id, page, size)


@router.get("/user/{user_id}/summary", response_model=UserRatingSummary)
async def user_rating_summary(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> UserRatingSummary:
    return await get_user_rating_summary(db, user_id)


@router.get("/transaction/{transaction_id}", response_model=list[RatingResponse])
async def transaction_ratings(
    transaction_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[RatingResponse]:
    return await get_ratings_for_transaction(db, transaction_id)


@router.get("/can-rate/{transaction_id}")
async def check_can_rate(
    transaction_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    result = await can_rate(db, current_user.id, transaction_id)
    return {"can_rate": result}
