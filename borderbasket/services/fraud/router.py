import math
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

from . import service
from .models import FraudCaseStatus, FraudSeverity
from .schemas import (
    AccountTakeoverCheckResponse,
    AMLScreenRequest,
    AMLScreenResponse,
    CollusionCheckResponse,
    DeviceFingerprintRequest,
    DeviceFingerprintResponse,
    DeviceRoleSeparationResponse,
    FraudCaseCreateRequest,
    FraudCaseListResponse,
    FraudCaseResponse,
    FraudCaseUpdateRequest,
    FraudRiskAssessment,
    IPAnomalyResponse,
    IPLogRequest,
    IPLogResponse,
    UserRiskHistoryResponse,
    VelocityCheckRequest,
    VelocityCheckResponse,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Device fingerprinting
# ---------------------------------------------------------------------------

@router.post("/device-fingerprint", response_model=DeviceFingerprintResponse, status_code=201)
async def record_device_fingerprint(
    payload: DeviceFingerprintRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.record_device_fingerprint(db, current_user.id, payload)


@router.get("/device-check/{fingerprint_hash}", response_model=DeviceRoleSeparationResponse)
async def check_device_role_separation(
    fingerprint_hash: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.check_device_role_separation(db, fingerprint_hash)


# ---------------------------------------------------------------------------
# IP monitoring
# ---------------------------------------------------------------------------

@router.post("/ip-log", response_model=IPLogResponse, status_code=201)
async def record_ip_log(
    payload: IPLogRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.record_ip_log(db, current_user.id, payload)


@router.get("/ip-anomaly/{user_id}", response_model=IPAnomalyResponse)
async def check_ip_anomaly(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.detect_ip_anomaly(db, user_id)


# ---------------------------------------------------------------------------
# Velocity
# ---------------------------------------------------------------------------

@router.post("/velocity-check", response_model=VelocityCheckResponse)
async def check_velocity(
    payload: VelocityCheckRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.check_velocity(
        db,
        current_user.id,
        payload.action_type,
        payload.window_minutes,
        payload.max_count,
    )


# ---------------------------------------------------------------------------
# AML screening
# ---------------------------------------------------------------------------

@router.post("/aml-screen", response_model=AMLScreenResponse, status_code=201)
async def aml_screen(
    payload: AMLScreenRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.screen_aml(db, current_user.id, payload)


# ---------------------------------------------------------------------------
# Collusion & account takeover
# ---------------------------------------------------------------------------

@router.get("/collusion-check/{user_id}", response_model=CollusionCheckResponse)
async def collusion_check(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.detect_collusion(db, user_id)


@router.get("/account-takeover-check/{user_id}", response_model=AccountTakeoverCheckResponse)
async def account_takeover_check(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.detect_account_takeover(db, user_id)


# ---------------------------------------------------------------------------
# Risk assessment
# ---------------------------------------------------------------------------

@router.get("/risk-assessment/{user_id}", response_model=FraudRiskAssessment)
async def risk_assessment(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.assess_user_risk(db, user_id)


# ---------------------------------------------------------------------------
# Fraud cases
# ---------------------------------------------------------------------------

@router.post("/cases", response_model=FraudCaseResponse, status_code=201)
async def create_fraud_case(
    payload: FraudCaseCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.create_fraud_case(
        db,
        user_id=payload.user_id,
        case_type=payload.case_type,
        severity=payload.severity,
        evidence=payload.evidence,
    )


@router.get("/cases", response_model=FraudCaseListResponse)
async def list_fraud_cases(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    status: FraudCaseStatus | None = Query(None),
    severity: FraudSeverity | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_fraud_cases(db, page, size, status, severity)
    return FraudCaseListResponse(
        items=[FraudCaseResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/cases/{case_id}", response_model=FraudCaseResponse)
async def get_fraud_case(
    case_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_fraud_case_or_404(db, case_id)


@router.put("/cases/{case_id}", response_model=FraudCaseResponse)
async def update_fraud_case(
    case_id: UUID,
    payload: FraudCaseUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.update_fraud_case(
        db,
        case_id,
        case_status=payload.status,
        notes=payload.notes,
        investigator_id=payload.investigator_id,
    )


# ---------------------------------------------------------------------------
# User risk history
# ---------------------------------------------------------------------------

@router.get("/user/{user_id}/history", response_model=UserRiskHistoryResponse)
async def get_user_risk_history(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_user_risk_history(db, user_id)
