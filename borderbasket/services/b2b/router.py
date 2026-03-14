import math
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

from . import service
from .schemas import (
    BulkRequestCreateRequest,
    BulkRequestListResponse,
    BulkRequestResponse,
    CompanyCreateRequest,
    CompanyListResponse,
    CompanyResponse,
    InvoiceListResponse,
    InvoiceResponse,
    SpendAnalytics,
    TeamMemberAddRequest,
    TeamMemberListResponse,
    TeamMemberResponse,
)

router = APIRouter()


# ── Corporate Accounts ──


@router.post("/companies", response_model=CompanyResponse, status_code=201)
async def create_company(
    payload: CompanyCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.create_company(db, current_user.id, payload)


@router.get("/companies/{company_id}", response_model=CompanyResponse)
async def get_company(
    company_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_company(db, company_id)


@router.get("/companies", response_model=CompanyListResponse)
async def list_companies(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_companies(db, page, size)
    return CompanyListResponse(
        items=[CompanyResponse.model_validate(c) for c in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


# ── Team Members ──


@router.post(
    "/companies/{company_id}/members",
    response_model=TeamMemberResponse,
    status_code=201,
)
async def add_team_member(
    company_id: UUID,
    payload: TeamMemberAddRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.add_team_member(db, company_id, payload, current_user.id)


@router.delete(
    "/companies/{company_id}/members/{user_id}",
    status_code=204,
)
async def remove_team_member(
    company_id: UUID,
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await service.remove_team_member(db, company_id, user_id)


@router.get(
    "/companies/{company_id}/members",
    response_model=TeamMemberListResponse,
)
async def list_team_members(
    company_id: UUID,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_team_members(db, company_id, page, size)
    return TeamMemberListResponse(
        items=[TeamMemberResponse.model_validate(m) for m in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


# ── Bulk Requests ──


@router.post(
    "/companies/{company_id}/bulk-requests",
    response_model=BulkRequestResponse,
    status_code=201,
)
async def create_bulk_request(
    company_id: UUID,
    payload: BulkRequestCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.create_bulk_request(db, company_id, current_user.id, payload)


@router.get("/bulk-requests/{bulk_id}", response_model=BulkRequestResponse)
async def get_bulk_request(
    bulk_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_bulk_request(db, bulk_id)


@router.get(
    "/companies/{company_id}/bulk-requests",
    response_model=BulkRequestListResponse,
)
async def list_bulk_requests(
    company_id: UUID,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_bulk_requests(db, company_id, page, size)
    return BulkRequestListResponse(
        items=[BulkRequestResponse.model_validate(b) for b in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.post("/bulk-requests/{bulk_id}/submit", response_model=BulkRequestResponse)
async def submit_bulk_request(
    bulk_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.submit_bulk_request(db, bulk_id)


# ── Invoices ──


@router.post(
    "/companies/{company_id}/invoices/generate",
    response_model=InvoiceResponse,
    status_code=201,
)
async def generate_invoice(
    company_id: UUID,
    period_start: datetime = Query(...),
    period_end: datetime = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.generate_invoice(db, company_id, period_start, period_end)


@router.get(
    "/companies/{company_id}/invoices",
    response_model=InvoiceListResponse,
)
async def list_invoices(
    company_id: UUID,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_invoices(db, company_id, page, size)
    return InvoiceListResponse(
        items=[InvoiceResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


# ── Analytics ──


@router.get("/companies/{company_id}/analytics", response_model=SpendAnalytics)
async def get_spend_analytics(
    company_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_spend_analytics(db, company_id)
