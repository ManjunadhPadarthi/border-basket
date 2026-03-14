from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from services.delivery_agent import service
from services.delivery_agent.schemas import (
    AgentListResponse,
    AgentRegisterRequest,
    AgentResponse,
    AssignmentCreateRequest,
    AssignmentListResponse,
    AssignmentResponse,
    AuctionBidRequest,
    AuctionCreateRequest,
    AuctionResponse,
    AvailabilityUpdate,
    InspectionRequest,
    InspectionResponse,
    OTPResponse,
    OTPVerifyRequest,
    RejectionHandleRequest,
)
from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

router = APIRouter()


# ── Agent profile ────────────────────────────────────────────────────────


@router.post("/", response_model=AgentResponse, status_code=status.HTTP_201_CREATED)
async def register_agent(
    payload: AgentRegisterRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    agent = await service.register_agent(db, current_user, payload)
    return AgentResponse.model_validate(agent)


@router.get("/me", response_model=AgentResponse)
async def get_my_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    agent = await service.get_agent_profile(db, current_user.id)
    return AgentResponse.model_validate(agent)


@router.get("/available", response_model=AgentListResponse)
async def list_available_agents(
    city: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.list_available_agents(db, city, page, size)


@router.put("/me/availability", response_model=AgentResponse)
async def toggle_availability(
    payload: AvailabilityUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    agent = await service.get_agent_profile(db, current_user.id)
    updated = await service.update_agent_availability(db, agent.id, payload.is_available)
    return AgentResponse.model_validate(updated)


# ── Assignments ──────────────────────────────────────────────────────────


@router.post(
    "/assignments",
    response_model=AssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_assignment(
    payload: AssignmentCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.create_assignment(db, payload, current_user.id)


@router.get("/assignments/{assignment_id}", response_model=AssignmentResponse)
async def get_assignment(
    assignment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_assignment(db, assignment_id)


@router.post("/assignments/{assignment_id}/otp", response_model=OTPResponse)
async def generate_otp(
    assignment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.generate_otp(db, assignment_id)


@router.post(
    "/assignments/{assignment_id}/verify-otp", response_model=AssignmentResponse
)
async def verify_otp(
    assignment_id: UUID,
    payload: OTPVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.verify_otp(db, assignment_id, payload.otp_code)


@router.post(
    "/assignments/{assignment_id}/inspection", response_model=InspectionResponse
)
async def submit_inspection(
    assignment_id: UUID,
    payload: InspectionRequest = Depends(),
    photos: list[UploadFile] | None = File(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    agent = await service.get_agent_profile(db, current_user.id)
    return await service.submit_inspection(db, assignment_id, agent.id, payload, photos)


@router.post("/assignments/{assignment_id}/rejection")
async def handle_rejection(
    assignment_id: UUID,
    payload: RejectionHandleRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.handle_rejection(db, assignment_id, payload.option)


@router.post(
    "/assignments/{assignment_id}/confirm-delivery",
    response_model=AssignmentResponse,
)
async def confirm_delivery(
    assignment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.confirm_delivery(db, assignment_id, current_user.id)


@router.get("/me/assignments", response_model=AssignmentListResponse)
async def list_my_assignments(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    agent = await service.get_agent_profile(db, current_user.id)
    return await service.get_agent_assignments(db, agent.id, page, size)


# ── Auctions ─────────────────────────────────────────────────────────────


@router.post(
    "/auctions", response_model=AuctionResponse, status_code=status.HTTP_201_CREATED
)
async def create_auction(
    payload: AuctionCreateRequest,
    assignment_id: UUID = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.create_auction(db, assignment_id, payload)


@router.post("/auctions/{auction_id}/bid", response_model=AuctionResponse)
async def place_bid(
    auction_id: UUID,
    payload: AuctionBidRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.place_bid(db, auction_id, current_user.id, payload.bid_cents)


@router.get("/auctions/{auction_id}", response_model=AuctionResponse)
async def get_auction(
    auction_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_auction(db, auction_id)
