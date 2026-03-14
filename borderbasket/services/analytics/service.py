import math
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from services.analytics.models import (
    MetricPeriod,
    Recommendation,
    RecommendationType,
    RouteAnalytics,
    UserBehaviorEvent,
    PlatformMetric,
)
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
from services.chargeback.models import ChargebackRecord
from services.dispute.models import Dispute
from services.escrow.models import EscrowAccount, EscrowStatus
from services.request.models import DeliveryRequest
from services.trip.models import Trip
from services.user.models import TrustTier, User


async def get_platform_dashboard(db: AsyncSession) -> PlatformDashboard:
    active_users_q = select(func.count()).select_from(User).where(User.is_active == True)  # noqa: E712
    total_trips_q = select(func.count()).select_from(Trip)
    total_requests_q = select(func.count()).select_from(DeliveryRequest)

    escrow_vol_q = (
        select(func.coalesce(func.sum(EscrowAccount.total_amount_cents), 0))
        .where(EscrowAccount.status == EscrowStatus.RELEASED)
    )
    gmv_q = select(func.coalesce(func.sum(EscrowAccount.total_amount_cents), 0))
    revenue_q = (
        select(func.coalesce(func.sum(EscrowAccount.platform_fee_cents), 0))
        .where(EscrowAccount.status == EscrowStatus.RELEASED)
    )

    total_disputes_q = select(func.count()).select_from(Dispute)
    total_chargebacks_q = select(func.count()).select_from(ChargebackRecord)

    trust_new_q = select(func.count()).select_from(User).where(User.trust_tier == TrustTier.NEW)
    trust_verified_q = select(func.count()).select_from(User).where(User.trust_tier == TrustTier.VERIFIED)
    trust_trusted_q = select(func.count()).select_from(User).where(User.trust_tier == TrustTier.TRUSTED)
    trust_elite_q = select(func.count()).select_from(User).where(User.trust_tier == TrustTier.ELITE)

    (
        active_users,
        total_trips,
        total_requests,
        transaction_volume_cents,
        gmv_cents,
        revenue_cents,
        total_disputes,
        total_chargebacks,
        trust_new,
        trust_verified,
        trust_trusted,
        trust_elite,
    ) = await _execute_scalars(
        db,
        active_users_q,
        total_trips_q,
        total_requests_q,
        escrow_vol_q,
        gmv_q,
        revenue_q,
        total_disputes_q,
        total_chargebacks_q,
        trust_new_q,
        trust_verified_q,
        trust_trusted_q,
        trust_elite_q,
    )

    completed_escrows = transaction_volume_cents or 0
    dispute_rate = (total_disputes / total_requests) if total_requests else 0.0
    chargeback_rate = (total_chargebacks / total_requests) if total_requests else 0.0

    avg_days_q = select(
        func.coalesce(func.avg(RouteAnalytics.avg_delivery_days), 0.0)
    )
    avg_days_result = await db.execute(avg_days_q)
    avg_delivery_days = float(avg_days_result.scalar_one())

    return PlatformDashboard(
        active_users=active_users,
        total_trips=total_trips,
        total_requests=total_requests,
        transaction_volume_cents=completed_escrows,
        gmv_cents=gmv_cents or 0,
        avg_delivery_days=round(avg_delivery_days, 2),
        dispute_rate=round(dispute_rate, 4),
        chargeback_rate=round(chargeback_rate, 4),
        trust_distribution={
            "NEW": trust_new,
            "VERIFIED": trust_verified,
            "TRUSTED": trust_trusted,
            "ELITE": trust_elite,
        },
        revenue_cents=revenue_cents or 0,
    )


async def _execute_scalars(db: AsyncSession, *queries):
    results = []
    for q in queries:
        res = await db.execute(q)
        results.append(res.scalar_one())
    return results


async def get_route_analytics(
    db: AsyncSession, origin: str, destination: str, period: str | None = None
) -> RouteAnalyticsResponse | None:
    stmt = select(RouteAnalytics).where(
        and_(
            func.lower(RouteAnalytics.origin_city) == origin.lower(),
            func.lower(RouteAnalytics.destination_city) == destination.lower(),
        )
    )
    if period:
        stmt = stmt.where(RouteAnalytics.period == period)
    stmt = stmt.order_by(RouteAnalytics.created_at.desc()).limit(1)

    result = await db.execute(stmt)
    row = result.scalar_one_or_none()
    if row is None:
        return None
    return RouteAnalyticsResponse.model_validate(row)


async def list_popular_routes(
    db: AsyncSession, page: int = 1, size: int = 20
) -> RouteListResponse:
    base_query = select(RouteAnalytics)

    count_q = select(func.count()).select_from(base_query.subquery())
    count_result = await db.execute(count_q)
    total = count_result.scalar_one()

    offset = (page - 1) * size
    data_q = (
        base_query
        .order_by(RouteAnalytics.demand_score.desc())
        .offset(offset)
        .limit(size)
    )
    result = await db.execute(data_q)
    rows = result.scalars().all()

    items = [RouteAnalyticsResponse.model_validate(r) for r in rows]
    return RouteListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


async def forecast_demand(
    db: AsyncSession, origin: str, destination: str
) -> DemandForecast:
    stmt = (
        select(RouteAnalytics)
        .where(
            and_(
                func.lower(RouteAnalytics.origin_city) == origin.lower(),
                func.lower(RouteAnalytics.destination_city) == destination.lower(),
            )
        )
        .order_by(RouteAnalytics.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    route = result.scalar_one_or_none()

    current_demand = route.demand_score if route else 0.0
    predicted = round(min(current_demand * 1.1, 100.0), 2)
    period_str = route.period if route else "N/A"

    return DemandForecast(
        origin=origin,
        destination=destination,
        current_demand=current_demand,
        predicted_demand=predicted,
        confidence=0.7,
        period=period_str,
    )


async def suggest_pricing(
    db: AsyncSession, origin: str, destination: str
) -> PricingSuggestion:
    stmt = (
        select(RouteAnalytics)
        .where(
            and_(
                func.lower(RouteAnalytics.origin_city) == origin.lower(),
                func.lower(RouteAnalytics.destination_city) == destination.lower(),
            )
        )
        .order_by(RouteAnalytics.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    route = result.scalar_one_or_none()

    avg_fee = route.avg_delivery_fee_cents if route else 2000
    suggested = avg_fee
    min_fee = int(avg_fee * 0.8)
    max_fee = int(avg_fee * 1.2)
    basis = "historical average" if route else "platform default"

    return PricingSuggestion(
        route=f"{origin} -> {destination}",
        suggested_fee_cents=suggested,
        min_fee_cents=min_fee,
        max_fee_cents=max_fee,
        basis=basis,
    )


async def generate_recommendations(
    db: AsyncSession, user_id: UUID
) -> list[RecommendationResponse]:
    stmt = (
        select(RouteAnalytics)
        .where(RouteAnalytics.demand_score > RouteAnalytics.supply_score)
        .order_by(
            (RouteAnalytics.demand_score - RouteAnalytics.supply_score).desc()
        )
        .limit(10)
    )
    result = await db.execute(stmt)
    routes = result.scalars().all()

    created: list[RecommendationResponse] = []
    for route in routes:
        score = round(
            min((route.demand_score - route.supply_score) / 100.0, 1.0), 3
        )
        rec = Recommendation(
            user_id=user_id,
            recommendation_type=RecommendationType.ROUTE,
            data={
                "origin_city": route.origin_city,
                "destination_city": route.destination_city,
                "demand_score": route.demand_score,
                "supply_score": route.supply_score,
            },
            score=score,
            seen=False,
            clicked=False,
        )
        db.add(rec)
        await db.flush()
        created.append(RecommendationResponse.model_validate(rec))

    return created


async def get_user_recommendations(
    db: AsyncSession, user_id: UUID, page: int = 1, size: int = 20
) -> RecommendationListResponse:
    base_query = select(Recommendation).where(Recommendation.user_id == user_id)

    count_q = select(func.count()).select_from(base_query.subquery())
    count_result = await db.execute(count_q)
    total = count_result.scalar_one()

    offset = (page - 1) * size
    data_q = (
        base_query
        .order_by(Recommendation.score.desc(), Recommendation.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    result = await db.execute(data_q)
    rows = result.scalars().all()

    items = [RecommendationResponse.model_validate(r) for r in rows]
    return RecommendationListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


async def track_event(
    db: AsyncSession, user_id: UUID, payload: TrackEventRequest
) -> None:
    event = UserBehaviorEvent(
        user_id=user_id,
        event_name=payload.event_name,
        properties=payload.properties,
        session_id=payload.session_id,
        device_type=payload.device_type,
        country=payload.country,
    )
    db.add(event)
    await db.flush()


async def record_metric(
    db: AsyncSession,
    name: str,
    value: float,
    dimension: str | None = None,
    period: MetricPeriod = MetricPeriod.DAILY,
) -> None:
    metric = PlatformMetric(
        metric_name=name,
        metric_value=value,
        dimension=dimension,
        period=period,
        recorded_at=datetime.now(timezone.utc),
    )
    db.add(metric)
    await db.flush()
