from uuid import UUID

from fastapi import APIRouter, Depends, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

from . import service
from .schemas import (
    ConfirmHandoffRequest,
    DeviceFingerprintRequest,
    DisputeRequest,
    EvidenceUploadResponse,
    GPSProximityResponse,
    GPSSubmitRequest,
    HandoffInitiateRequest,
    HandoffResponse,
    VerifyPINRequest,
    VerifyQRRequest,
)

router = APIRouter()


@router.post("/", response_model=HandoffResponse, status_code=201)
async def initiate_handoff(
    payload: HandoffInitiateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    handoff = await service.initiate_handoff(db, payload)
    return handoff


@router.get("/{handoff_id}", response_model=HandoffResponse)
async def get_handoff(
    handoff_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_handoff_by_id(db, handoff_id)


@router.post("/{handoff_id}/verify-qr", response_model=HandoffResponse)
async def verify_qr(
    handoff_id: UUID,
    payload: VerifyQRRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.verify_qr(db, handoff_id, payload)


@router.post("/{handoff_id}/verify-pin", response_model=HandoffResponse)
async def verify_pin(
    handoff_id: UUID,
    payload: VerifyPINRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.verify_pin(db, handoff_id, payload)


@router.post("/{handoff_id}/gps", response_model=GPSProximityResponse)
async def submit_gps(
    handoff_id: UUID,
    payload: GPSSubmitRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.submit_gps(db, handoff_id, current_user.id, payload)


@router.post("/{handoff_id}/evidence", response_model=EvidenceUploadResponse)
async def upload_evidence(
    handoff_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    evidence = await service.upload_evidence_photo(
        db, handoff_id, current_user.id, file
    )
    return EvidenceUploadResponse(
        evidence_id=evidence.id,
        evidence_type=evidence.evidence_type,
        s3_key=evidence.s3_key,
    )


@router.post("/{handoff_id}/device-fingerprint", response_model=EvidenceUploadResponse)
async def log_device_fingerprint(
    handoff_id: UUID,
    payload: DeviceFingerprintRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    evidence = await service.log_device_fingerprint(
        db,
        handoff_id,
        current_user.id,
        device_info=payload.device_info,
        gps_latitude=payload.gps_latitude,
        gps_longitude=payload.gps_longitude,
    )
    return EvidenceUploadResponse(
        evidence_id=evidence.id,
        evidence_type=evidence.evidence_type,
        s3_key=evidence.s3_key,
    )


@router.post("/{handoff_id}/confirm", response_model=HandoffResponse)
async def confirm_handoff(
    handoff_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.confirm_handoff(db, handoff_id)


@router.post("/{handoff_id}/dispute", response_model=HandoffResponse)
async def file_dispute(
    handoff_id: UUID,
    payload: DisputeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.file_dispute(
        db, handoff_id, current_user.id, payload.reason
    )
