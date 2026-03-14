import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, Float, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import UUID, Base, TimestampMixin


class MetricPeriod(str, enum.Enum):
    HOURLY = "HOURLY"
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"


class RecommendationType(str, enum.Enum):
    ROUTE = "ROUTE"
    TRAVELER = "TRAVELER"
    REQUEST = "REQUEST"


class PlatformMetric(Base, TimestampMixin):
    __tablename__ = "platform_metrics"

    metric_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    dimension: Mapped[str | None] = mapped_column(String(100), nullable=True)
    period: Mapped[MetricPeriod] = mapped_column(
        Enum(MetricPeriod, name="metric_period_enum", create_constraint=True),
        nullable=False,
        default=MetricPeriod.DAILY,
        server_default=MetricPeriod.DAILY.value,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class RouteAnalytics(Base, TimestampMixin):
    __tablename__ = "route_analytics"

    origin_city: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    destination_city: Mapped[str] = mapped_column(
        String(255), nullable=False, index=True
    )
    period: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    trip_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_delivery_fee_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    avg_delivery_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    demand_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    supply_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


class UserBehaviorEvent(Base, TimestampMixin):
    __tablename__ = "user_behavior_events"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(), nullable=False, index=True)
    event_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    properties: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    device_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)


class Recommendation(Base, TimestampMixin):
    __tablename__ = "recommendations"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(), nullable=False, index=True)
    recommendation_type: Mapped[RecommendationType] = mapped_column(
        Enum(
            RecommendationType,
            name="recommendation_type_enum",
            create_constraint=True,
        ),
        nullable=False,
    )
    data: Mapped[dict] = mapped_column(JSON, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    seen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    clicked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
