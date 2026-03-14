from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse
from services.analytics.models import MetricPeriod, RecommendationType


class PlatformDashboard(BaseModel):
    active_users: int
    total_trips: int
    total_requests: int
    transaction_volume_cents: int
    gmv_cents: int
    avg_delivery_days: float
    dispute_rate: float
    chargeback_rate: float
    trust_distribution: dict
    revenue_cents: int


class RouteAnalyticsResponse(BaseModel):
    id: UUID
    origin_city: str
    destination_city: str
    period: str
    trip_count: int
    request_count: int
    avg_delivery_fee_cents: int
    avg_delivery_days: float
    demand_score: float
    supply_score: float
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


RouteListResponse = PaginatedResponse[RouteAnalyticsResponse]


class DemandForecast(BaseModel):
    origin: str
    destination: str
    current_demand: float
    predicted_demand: float
    confidence: float
    period: str


class PricingSuggestion(BaseModel):
    route: str
    suggested_fee_cents: int
    min_fee_cents: int
    max_fee_cents: int
    basis: str


class RecommendationResponse(BaseModel):
    id: UUID
    user_id: UUID
    recommendation_type: RecommendationType
    data: dict
    score: float
    seen: bool
    clicked: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


RecommendationListResponse = PaginatedResponse[RecommendationResponse]


class TrackEventRequest(BaseModel):
    event_name: str = Field(..., min_length=1, max_length=100)
    properties: dict | None = None
    session_id: str | None = Field(None, max_length=100)
    device_type: str | None = Field(None, max_length=50)
    country: str | None = Field(None, max_length=100)
