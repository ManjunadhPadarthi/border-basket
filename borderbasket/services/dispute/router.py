import math
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

from . import service
from .models import DisputeStatus
from .schemas import (
    AppealRequest,
    DisputeCreateRequest,
    DisputeListResponse,
    DisputeResponse,
    EvidenceResponse,
    EvidenceSubmitRequest,
    ResolutionRequest,
)

router = APIRouter()


@router.post("/", response_model=DisputeResponse, status_code=201)
async def create_dispute(
    payload: DisputeCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    dispute = await service.file_dispute(db, current_user.id, payload)
    return await service._to_response(db, dispute)


@router.get("/queue", response_model=DisputeListResponse)
async def get_review_queue(
    status_filter: DisputeStatus | None = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.get_disputes_queue(db, status_filter, page, size)
    return DisputeListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=max(1, math.ceil(total / size)),
    )


@router.get("/user/{user_id}", response_model=DisputeListResponse)
async def get_user_disputes(
    user_id: UUID,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.get_disputes_by_user(db, user_id, page, size)
    return DisputeListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=max(1, math.ceil(total / size)),
    )


@router.get("/{dispute_id}", response_model=DisputeResponse)
async def get_dispute(
    dispute_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_dispute_by_id(db, dispute_id)


@router.post("/{dispute_id}/evidence", response_model=EvidenceResponse, status_code=201)
async def submit_evidence(
    dispute_id: UUID,
    body: EvidenceSubmitRequest = Depends(),
    file: UploadFile | None = File(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    file_bytes: bytes | None = None
    filename: str | None = None
    content_type: str | None = None
    if file is not None:
        file_bytes = await file.read()
        filename = file.filename
        content_type = file.content_type

    evidence = await service.submit_evidence(
        db=db,
        dispute_id=dispute_id,
        user_id=current_user.id,
        evidence_type=body.evidence_type,
        content=body.content,
        file_bytes=file_bytes,
        filename=filename,
        content_type=content_type,
    )
    return evidence


@router.post("/{dispute_id}/auto-review", response_model=DisputeResponse)
async def auto_review(
    dispute_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await service.auto_collect_evidence(db, dispute_id)
    dispute = await service.run_auto_review(db, dispute_id)
    return await service._to_response(db, dispute)


@router.post("/{dispute_id}/resolve", response_model=DisputeResponse)
async def resolve_dispute(
    dispute_id: UUID,
    payload: ResolutionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    dispute = await service.resolve_dispute(
        db=db,
        dispute_id=dispute_id,
        resolver_id=str(current_user.id),
        resolution=payload.resolution,
        refund_amount_cents=payload.refund_amount_cents,
        reason=payload.reason,
    )
    return await service._to_response(db, dispute)


@router.post("/{dispute_id}/appeal", response_model=DisputeResponse)
async def file_appeal(
    dispute_id: UUID,
    payload: AppealRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    dispute = await service.file_appeal(
        db, dispute_id, current_user.id, payload.reason
    )
    return await service._to_response(db, dispute)
