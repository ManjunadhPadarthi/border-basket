import logging
import math
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import bcrypt as _bcrypt
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from services.delivery_agent.models import (
    AgentAssignment,
    AgentInspection,
    AssignmentStatus,
    AuctionStatus,
    DeliveryAgent,
    RejectionAuction,
)
from services.delivery_agent.schemas import (
    AgentListResponse,
    AgentRegisterRequest,
    AgentResponse,
    AssignmentCreateRequest,
    AssignmentListResponse,
    AssignmentResponse,
    AuctionCreateRequest,
    AuctionResponse,
    InspectionRequest,
    InspectionResponse,
    OTPResponse,
    RejectionOption,
)
from services.user.models import User
from shared.audit import audit, AuditAction
from shared.events.kafka import get_producer
from shared.s3 import upload_file

logger = logging.getLogger(__name__)

OTP_LENGTH = 8
OTP_TTL_MINUTES = 15
MAX_OTP_ATTEMPTS = 3
AUCTION_DURATION_HOURS = 48


# ── Agent CRUD ───────────────────────────────────────────────────────────


async def register_agent(
    db: AsyncSession, user: User, payload: AgentRegisterRequest
) -> DeliveryAgent:
    existing = await db.execute(
        select(DeliveryAgent).where(DeliveryAgent.user_id == user.id)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent profile already exists for this user",
        )

    agent = DeliveryAgent(
        user_id=user.id,
        vehicle_type=payload.vehicle_type,
        current_city=payload.current_city,
    )
    db.add(agent)
    await db.flush()
    await db.refresh(agent)

    try:
        producer = await get_producer()
        await producer.publish("delivery-agent-events", _agent_registered_event(agent))
    except Exception:
        logger.exception("Failed to publish agent-registered event for %s", agent.id)

    await audit(db, action=AuditAction.AGENT_REGISTERED, user_id=user.id, resource_type="agent", resource_id=agent.id)
    return agent


async def get_agent_profile(db: AsyncSession, user_id: UUID) -> DeliveryAgent:
    result = await db.execute(
        select(DeliveryAgent).where(DeliveryAgent.user_id == user_id)
    )
    agent = result.scalar_one_or_none()
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent profile not found",
        )
    return agent


async def list_available_agents(
    db: AsyncSession, city: str | None, page: int, size: int
) -> AgentListResponse:
    base = select(DeliveryAgent).where(
        DeliveryAgent.is_available == True,  # noqa: E712
        DeliveryAgent.is_active == True,  # noqa: E712
    )
    if city:
        base = base.where(func.lower(DeliveryAgent.current_city) == city.lower())

    count_q = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_q)).scalar_one()

    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(DeliveryAgent.average_rating.desc()).offset(offset).limit(size)
        )
    ).scalars().all()

    items = [AgentResponse.model_validate(a) for a in rows]
    return AgentListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


async def update_agent_availability(
    db: AsyncSession, agent_id: UUID, available: bool
) -> DeliveryAgent:
    agent = await db.get(DeliveryAgent, agent_id)
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found"
        )
    agent.is_available = available
    await db.flush()
    await db.refresh(agent)
    return agent


# ── Assignments ──────────────────────────────────────────────────────────


async def create_assignment(
    db: AsyncSession, payload: AssignmentCreateRequest, assigner_id: UUID
) -> AssignmentResponse:
    agent = await _get_agent_for_user(db, assigner_id)

    assignment = AgentAssignment(
        agent_id=agent.id,
        transaction_id=payload.transaction_id,
        trip_id=payload.trip_id,
        handoff_mode=payload.handoff_mode,
        status=AssignmentStatus.ASSIGNED,
    )
    db.add(assignment)
    await db.flush()
    await db.refresh(assignment)

    try:
        producer = await get_producer()
        await producer.publish(
            "delivery-agent-events", _assignment_created_event(assignment)
        )
    except Exception:
        logger.exception("Failed to publish assignment-created event %s", assignment.id)

    await audit(db, action=AuditAction.AGENT_ASSIGNMENT_CREATED, user_id=agent.user_id, resource_type="assignment", resource_id=assignment.id)
    return await _build_assignment_response(db, assignment)


async def get_assignment(db: AsyncSession, assignment_id: UUID) -> AssignmentResponse:
    assignment = await db.get(AgentAssignment, assignment_id)
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )
    return await _build_assignment_response(db, assignment)


async def get_agent_assignments(
    db: AsyncSession, agent_id: UUID, page: int, size: int
) -> AssignmentListResponse:
    base = select(AgentAssignment).where(AgentAssignment.agent_id == agent_id)
    total = (
        await db.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()

    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(AgentAssignment.created_at.desc()).offset(offset).limit(size)
        )
    ).scalars().all()

    items = [await _build_assignment_response(db, a) for a in rows]
    return AssignmentListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


# ── OTP ──────────────────────────────────────────────────────────────────


async def generate_otp(db: AsyncSession, assignment_id: UUID) -> OTPResponse:
    assignment = await db.get(AgentAssignment, assignment_id)
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )

    plain_otp = "".join(secrets.choice("0123456789") for _ in range(OTP_LENGTH))
    hashed = _bcrypt.hashpw(plain_otp.encode(), _bcrypt.gensalt())

    expires_at = datetime.now(timezone.utc) + timedelta(minutes=OTP_TTL_MINUTES)

    assignment.otp_hash = hashed.decode()
    assignment.otp_expires_at = expires_at
    assignment.otp_attempts = 0
    await db.flush()

    return OTPResponse(otp_code=plain_otp, expires_at=expires_at)


async def verify_otp(
    db: AsyncSession, assignment_id: UUID, otp_code: str
) -> AssignmentResponse:
    assignment = await db.get(AgentAssignment, assignment_id)
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )

    if not assignment.otp_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="No OTP has been generated"
        )

    if assignment.otp_attempts >= MAX_OTP_ATTEMPTS:
        assignment.status = AssignmentStatus.CANCELLED
        await db.flush()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Max OTP attempts exceeded — assignment escalated",
        )

    if assignment.otp_expires_at and assignment.otp_expires_at < datetime.now(
        timezone.utc
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="OTP has expired"
        )

    if not _bcrypt.checkpw(otp_code.encode(), assignment.otp_hash.encode()):
        assignment.otp_attempts += 1
        await db.flush()
        remaining = MAX_OTP_ATTEMPTS - assignment.otp_attempts
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid OTP — {remaining} attempt(s) remaining",
        )

    assignment.traveler_handoff_at = datetime.now(timezone.utc)
    assignment.status = AssignmentStatus.WITH_TRAVELER
    assignment.otp_hash = None
    await db.flush()
    await db.refresh(assignment)

    return await _build_assignment_response(db, assignment)


# ── Inspection ───────────────────────────────────────────────────────────


async def submit_inspection(
    db: AsyncSession,
    assignment_id: UUID,
    agent_id: UUID,
    payload: InspectionRequest,
    photo_files: list[UploadFile] | None = None,
) -> InspectionResponse:
    assignment = await db.get(AgentAssignment, assignment_id)
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )
    if assignment.agent_id != agent_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the assigned agent can inspect",
        )

    photo_keys: list[str] = []
    if photo_files:
        for f in photo_files:
            data = await f.read()
            key = await upload_file(
                data=data,
                filename=f.filename or "inspection.bin",
                content_type=f.content_type or "application/octet-stream",
                folder=f"inspections/{assignment_id}",
            )
            photo_keys.append(key)

    inspection = AgentInspection(
        assignment_id=assignment_id,
        agent_id=agent_id,
        photo_keys=photo_keys or None,
        identity_check=payload.identity_check,
        brand_check=payload.brand_check,
        condition_check=payload.condition_check,
        quantity_check=payload.quantity_check,
        packaging_check=payload.packaging_check,
        value_check=payload.value_check,
        accepted=payload.accepted,
        rejection_reason=payload.rejection_reason,
        notes=payload.notes,
    )
    db.add(inspection)

    assignment.status = (
        AssignmentStatus.ACCEPTED if payload.accepted else AssignmentStatus.REJECTED
    )
    await db.flush()
    await db.refresh(inspection)

    try:
        producer = await get_producer()
        await producer.publish(
            "delivery-agent-events", _inspection_event(inspection)
        )
    except Exception:
        logger.exception("Failed to publish inspection event for %s", inspection.id)

    return InspectionResponse.model_validate(inspection)


# ── Rejection handling ───────────────────────────────────────────────────


async def handle_rejection(
    db: AsyncSession, assignment_id: UUID, option: RejectionOption
) -> dict:
    assignment = await db.get(AgentAssignment, assignment_id)
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )
    if assignment.status != AssignmentStatus.REJECTED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Assignment is not in REJECTED status",
        )

    if option == RejectionOption.AUCTION:
        return {"action": "AUCTION", "detail": "Create an auction via POST /auctions"}
    elif option == RejectionOption.REINSPECT:
        assignment.status = AssignmentStatus.INSPECTING
        await db.flush()
        return {"action": "REINSPECT", "detail": "Assignment returned to INSPECTING"}
    elif option == RejectionOption.DISPUTE:
        return {"action": "DISPUTE", "detail": "Dispute opened — support will review"}
    else:
        return {"action": "RENEGOTIATE", "detail": "Renegotiation initiated between parties"}


# ── Delivery confirmation ────────────────────────────────────────────────


async def confirm_delivery(
    db: AsyncSession, assignment_id: UUID, user_id: UUID
) -> AssignmentResponse:
    assignment = await db.get(AgentAssignment, assignment_id)
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )

    if assignment.status not in (
        AssignmentStatus.DELIVERING,
        AssignmentStatus.ACCEPTED,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot confirm delivery from status {assignment.status.value}",
        )

    assignment.status = AssignmentStatus.DELIVERED
    assignment.delivery_confirmed_at = datetime.now(timezone.utc)
    await db.flush()

    agent = await db.get(DeliveryAgent, assignment.agent_id)
    if agent:
        agent.total_deliveries += 1
        await db.flush()

    await db.refresh(assignment)

    try:
        producer = await get_producer()
        await producer.publish(
            "delivery-agent-events", _delivery_confirmed_event(assignment)
        )
    except Exception:
        logger.exception(
            "Failed to publish delivery-confirmed event for %s", assignment.id
        )

    await audit(db, action=AuditAction.AGENT_DELIVERY_CONFIRMED, user_id=user_id, resource_type="assignment", resource_id=assignment.id)
    return await _build_assignment_response(db, assignment)


# ── Auctions ─────────────────────────────────────────────────────────────


async def create_auction(
    db: AsyncSession, assignment_id: UUID, payload: AuctionCreateRequest
) -> AuctionResponse:
    assignment = await db.get(AgentAssignment, assignment_id)
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )
    if assignment.status != AssignmentStatus.REJECTED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Auctions can only be created for rejected assignments",
        )

    inspection_result = await db.execute(
        select(AgentInspection).where(
            AgentInspection.assignment_id == assignment_id
        ).order_by(AgentInspection.created_at.desc())
    )
    inspection = inspection_result.scalar_one_or_none()
    photo_keys = inspection.photo_keys if inspection else None

    auction = RejectionAuction(
        assignment_id=assignment_id,
        item_description=payload.item_description,
        starting_price_cents=payload.starting_price_cents,
        current_bid_cents=None,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=AUCTION_DURATION_HOURS),
        photo_keys=photo_keys,
    )
    db.add(auction)
    await db.flush()
    await db.refresh(auction)
    return AuctionResponse.model_validate(auction)


async def place_bid(
    db: AsyncSession, auction_id: UUID, user_id: UUID, bid_cents: int
) -> AuctionResponse:
    auction = await db.get(RejectionAuction, auction_id)
    if not auction:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Auction not found"
        )
    if auction.status != AuctionStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Auction is not active"
        )
    if auction.expires_at < datetime.now(timezone.utc):
        auction.status = AuctionStatus.EXPIRED
        await db.flush()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Auction has expired"
        )

    min_bid = auction.current_bid_cents or auction.starting_price_cents
    if bid_cents <= min_bid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Bid must exceed current bid of {min_bid} cents",
        )

    auction.current_bid_cents = bid_cents
    auction.highest_bidder_id = user_id
    await db.flush()
    await db.refresh(auction)
    return AuctionResponse.model_validate(auction)


async def get_auction(db: AsyncSession, auction_id: UUID) -> AuctionResponse:
    auction = await db.get(RejectionAuction, auction_id)
    if not auction:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Auction not found"
        )
    return AuctionResponse.model_validate(auction)


# ── Helpers ──────────────────────────────────────────────────────────────


async def _get_agent_for_user(db: AsyncSession, user_id: UUID) -> DeliveryAgent:
    result = await db.execute(
        select(DeliveryAgent).where(DeliveryAgent.user_id == user_id)
    )
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent profile not found — register first",
        )
    return agent


async def _build_assignment_response(
    db: AsyncSession, assignment: AgentAssignment
) -> AssignmentResponse:
    agent = await db.get(DeliveryAgent, assignment.agent_id)
    agent_name: str | None = None
    if agent:
        user = await db.get(User, agent.user_id)
        if user:
            agent_name = user.full_name

    return AssignmentResponse(
        id=assignment.id,
        agent_id=assignment.agent_id,
        transaction_id=assignment.transaction_id,
        trip_id=assignment.trip_id,
        handoff_mode=assignment.handoff_mode,
        status=assignment.status,
        otp_expires_at=assignment.otp_expires_at,
        otp_attempts=assignment.otp_attempts,
        traveler_handoff_at=assignment.traveler_handoff_at,
        delivery_confirmed_at=assignment.delivery_confirmed_at,
        address_revealed_at=assignment.address_revealed_at,
        agent_name=agent_name,
        created_at=assignment.created_at,
        updated_at=assignment.updated_at,
    )


# ── Kafka event helpers ──────────────────────────────────────────────────


def _agent_registered_event(agent: DeliveryAgent) -> "dict":
    from pydantic import BaseModel as _BM

    class _Evt(_BM):
        event_type: str = "AgentRegistered"
        agent_id: UUID
        user_id: UUID
        timestamp: datetime

    return _Evt(
        agent_id=agent.id,
        user_id=agent.user_id,
        timestamp=datetime.now(timezone.utc),
    )


def _assignment_created_event(assignment: AgentAssignment) -> "dict":
    from pydantic import BaseModel as _BM

    class _Evt(_BM):
        event_type: str = "AssignmentCreated"
        assignment_id: UUID
        agent_id: UUID
        transaction_id: UUID
        timestamp: datetime

    return _Evt(
        assignment_id=assignment.id,
        agent_id=assignment.agent_id,
        transaction_id=assignment.transaction_id,
        timestamp=datetime.now(timezone.utc),
    )


def _inspection_event(inspection: AgentInspection) -> "dict":
    from pydantic import BaseModel as _BM

    class _Evt(_BM):
        event_type: str = "InspectionCompleted"
        inspection_id: UUID
        assignment_id: UUID
        accepted: bool
        timestamp: datetime

    return _Evt(
        inspection_id=inspection.id,
        assignment_id=inspection.assignment_id,
        accepted=inspection.accepted,
        timestamp=datetime.now(timezone.utc),
    )


def _delivery_confirmed_event(assignment: AgentAssignment) -> "dict":
    from pydantic import BaseModel as _BM

    class _Evt(_BM):
        event_type: str = "DeliveryConfirmed"
        assignment_id: UUID
        agent_id: UUID
        timestamp: datetime

    return _Evt(
        assignment_id=assignment.id,
        agent_id=assignment.agent_id,
        timestamp=datetime.now(timezone.utc),
    )
