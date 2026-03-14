from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_db
from services.user.dependencies import get_current_user
from services.user.models import User
from services.analytics import service
from services.analytics.schemas import (
    DemandForecast,
    PlatformDashboard,
    PricingSuggestion,
    RecommendationListResponse,
    RecommendationResponse,
    RouteAnalyticsResponse,
    RouteListResponse,
    TrackEventRequest,
)

router = APIRouter()


@router.get("/dashboard", response_model=PlatformDashboard)
async def platform_dashboard(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_platform_dashboard(db)


@router.get("/routes/popular", response_model=RouteListResponse)
async def popular_routes(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.list_popular_routes(db, page, size)


@router.get("/routes/{origin}/{destination}", response_model=RouteAnalyticsResponse)
async def route_analytics(
    origin: str,
    destination: str,
    period: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await service.get_route_analytics(db, origin, destination, period)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No analytics found for route {origin} -> {destination}",
        )
    return result


@router.get("/demand-forecast/{origin}/{destination}", response_model=DemandForecast)
async def demand_forecast(
    origin: str,
    destination: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.forecast_demand(db, origin, destination)


@router.get(
    "/pricing-suggestion/{origin}/{destination}",
    response_model=PricingSuggestion,
)
async def pricing_suggestion(
    origin: str,
    destination: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.suggest_pricing(db, origin, destination)


@router.post(
    "/recommendations/generate",
    response_model=list[RecommendationResponse],
    status_code=201,
)
async def generate_recommendations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.generate_recommendations(db, current_user.id)


@router.get("/recommendations/me", response_model=RecommendationListResponse)
async def my_recommendations(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_user_recommendations(db, current_user.id, page, size)


@router.post("/track", status_code=202)
async def track_event(
    payload: TrackEventRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await service.track_event(db, current_user.id, payload)
    return {"status": "accepted"}
