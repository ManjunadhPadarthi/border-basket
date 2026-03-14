"""
BorderBasket API Gateway
========================
Central FastAPI application aggregating all microservice routers.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from shared.logging_config import setup_logging

setup_logging(level="INFO", json_logs=False, log_to_file=True)

from services.user.router import router as user_router
from services.trip.router import router as trip_router
from services.request.router import router as request_router
from services.escrow.router import router as escrow_router
from services.handoff.router import router as handoff_router
from services.notification.router import router as notification_router
from services.rating.router import router as rating_router
from services.verification.router import router as verification_router
from services.chat.router import router as chat_router
from services.chat.websocket import websocket_endpoint
from services.dispute.router import router as dispute_router
from services.search.router import router as search_router
from services.delivery_agent.router import router as delivery_agent_router
from services.chargeback.router import router as chargeback_router
from services.fraud.router import router as fraud_router
from services.insurance.router import router as insurance_router
from services.finance.router import router as finance_router
from services.b2b.router import router as b2b_router
from services.support.router import router as support_router
from services.analytics.router import router as analytics_router
from services.country.router import router as country_router
from services.admin.router import router as admin_router
from shared.config import get_settings
from shared.database import engine
from shared.events.kafka import init_producer
from shared.middleware import CorrelationIDMiddleware, RateLimitMiddleware, RequestLoggingMiddleware
from shared.models.base import Base
from shared.schemas.common import HealthResponse

# Import all models so Base.metadata sees them
import services.user.models  # noqa: F401
import services.trip.models  # noqa: F401
import services.request.models  # noqa: F401
import services.escrow.models  # noqa: F401
import services.handoff.models  # noqa: F401
import services.notification.models  # noqa: F401
import services.rating.models  # noqa: F401
import services.verification.models  # noqa: F401
import services.chat.models  # noqa: F401
import services.dispute.models  # noqa: F401
import services.delivery_agent.models  # noqa: F401
import services.chargeback.models  # noqa: F401
import services.fraud.models  # noqa: F401
import services.insurance.models  # noqa: F401
import services.finance.models  # noqa: F401
import services.b2b.models  # noqa: F401
import services.support.models  # noqa: F401
import services.analytics.models  # noqa: F401
import services.country.models  # noqa: F401
import services.admin.models  # noqa: F401
import shared.audit  # noqa: F401  — registers AuditLog table

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("BorderBasket API starting up...")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables ready")

    producer = await init_producer()
    if producer:
        logger.info("Kafka producer connected")

    yield

    if producer:
        await producer.stop()
    logger.info("BorderBasket API shut down")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="BorderBasket API",
        description="P2P cross-border delivery marketplace",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(CorrelationIDMiddleware)
    app.add_middleware(RateLimitMiddleware, calls=100, period=60)

    app.include_router(user_router, prefix="/api/v1/users", tags=["Users"])
    app.include_router(trip_router, prefix="/api/v1/trips", tags=["Trips"])
    app.include_router(request_router, prefix="/api/v1/requests", tags=["Requests"])
    app.include_router(escrow_router, prefix="/api/v1/escrow", tags=["Escrow"])
    app.include_router(handoff_router, prefix="/api/v1/handoffs", tags=["Handoffs"])
    app.include_router(notification_router, prefix="/api/v1/notifications", tags=["Notifications"])
    app.include_router(rating_router, prefix="/api/v1/ratings", tags=["Ratings"])

    # Phase 2 — Trust & Verification
    app.include_router(verification_router, prefix="/api/v1/verification", tags=["Verification"])
    app.include_router(chat_router, prefix="/api/v1/chat", tags=["Chat"])
    app.include_router(dispute_router, prefix="/api/v1/disputes", tags=["Disputes"])
    app.include_router(search_router, prefix="/api/v1/search", tags=["Search"])

    app.add_api_websocket_route("/api/v1/chat/ws/{room_id}", websocket_endpoint)

    # Phase 3 — Scale: Delivery Agents & Fraud Prevention
    app.include_router(delivery_agent_router, prefix="/api/v1/agents", tags=["Delivery Agents"])
    app.include_router(chargeback_router, prefix="/api/v1/chargebacks", tags=["Chargeback Prevention"])
    app.include_router(fraud_router, prefix="/api/v1/fraud", tags=["Fraud Detection"])

    # Phase 4 — Growth & Enterprise
    app.include_router(insurance_router, prefix="/api/v1/insurance", tags=["Insurance"])
    app.include_router(finance_router, prefix="/api/v1/finance", tags=["Financial Services"])
    app.include_router(b2b_router, prefix="/api/v1/b2b", tags=["B2B Enterprise"])
    app.include_router(support_router, prefix="/api/v1/support", tags=["Customer Support"])
    app.include_router(analytics_router, prefix="/api/v1/analytics", tags=["Analytics"])
    app.include_router(country_router, prefix="/api/v1/countries", tags=["Multi-Country"])
    app.include_router(admin_router, prefix="/api/v1/admin", tags=["Admin Dashboard"])

    @app.get("/health", response_model=HealthResponse, tags=["System"])
    async def health_check():
        return HealthResponse(
            status="ok",
            service="borderbasket-gateway",
            timestamp=datetime.now(timezone.utc),
        )

    @app.get("/api/v1/health/services", tags=["System"])
    async def services_health():
        return {
            "gateway": "ok",
            "services": {
                "user": "ok",
                "trip": "ok",
                "request": "ok",
                "escrow": "ok",
                "handoff": "ok",
                "notification": "ok",
                "rating": "ok",
                "verification": "ok",
                "chat": "ok",
                "dispute": "ok",
                "search": "ok",
                "delivery_agent": "ok",
                "chargeback": "ok",
                "fraud": "ok",
                "insurance": "ok",
                "finance": "ok",
                "b2b": "ok",
                "support": "ok",
                "analytics": "ok",
                "country": "ok",
                "admin": "ok",
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("gateway.main:app", host="0.0.0.0", port=6969, reload=True)
