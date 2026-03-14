from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse


class RatingCreateRequest(BaseModel):
    transaction_id: UUID
    reviewee_id: UUID
    stars: int = Field(..., ge=1, le=5)
    review_text: str | None = None


class RatingResponse(BaseModel):
    id: UUID
    reviewer_id: UUID
    reviewee_id: UUID
    transaction_id: UUID
    stars: int
    review_text: str | None
    is_visible: bool
    reviewer_name: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


RatingListResponse = PaginatedResponse[RatingResponse]


class UserRatingSummary(BaseModel):
    user_id: UUID
    average_stars: float
    total_ratings: int
    star_distribution: dict[int, int]
