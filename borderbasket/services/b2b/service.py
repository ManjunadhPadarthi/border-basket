import logging
import math
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import audit, AuditAction
from shared.events.kafka import get_producer
from shared.schemas.events import CorporateAccountCreatedEvent

from .models import (
    BulkRequest,
    BulkRequestStatus,
    CorporateAccount,
    Invoice,
    InvoiceStatus,
    TeamMember,
    TeamRole,
)
from .schemas import (
    BulkRequestCreateRequest,
    CompanyCreateRequest,
    SpendAnalytics,
    TeamMemberAddRequest,
)

logger = logging.getLogger(__name__)

VOLUME_DISCOUNT_TIERS = [
    (50, 0.15),
    (20, 0.10),
    (5, 0.05),
]


def _calculate_volume_discount(item_count: int) -> float:
    for threshold, discount in VOLUME_DISCOUNT_TIERS:
        if item_count >= threshold:
            return discount
    return 0.0


# ── Corporate Account ──


async def create_company(
    db: AsyncSession, owner_id: UUID, payload: CompanyCreateRequest
) -> CorporateAccount:
    company = CorporateAccount(
        company_name=payload.company_name,
        registration_number=payload.registration_number,
        tax_id=payload.tax_id,
        industry=payload.industry,
        country=payload.country,
        address=payload.address,
        owner_user_id=owner_id,
    )
    db.add(company)
    await db.flush()

    owner_member = TeamMember(
        company_id=company.id,
        user_id=owner_id,
        role=TeamRole.OWNER,
    )
    db.add(owner_member)
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "b2b.events",
            CorporateAccountCreatedEvent(
                timestamp=datetime.now(timezone.utc),
                company_id=company.id,
                company_name=company.company_name,
            ),
        )
    except Exception:
        logger.exception("Failed to publish CorporateAccountCreatedEvent")

    await audit(db, action=AuditAction.COMPANY_CREATED, user_id=owner_id, resource_type="company", resource_id=company.id, detail=f"name={company.company_name}")
    return company


async def get_company(db: AsyncSession, company_id: UUID) -> CorporateAccount:
    result = await db.execute(
        select(CorporateAccount).where(CorporateAccount.id == company_id)
    )
    company = result.scalar_one_or_none()
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Corporate account not found.",
        )
    return company


async def list_companies(
    db: AsyncSession, page: int = 1, size: int = 20
) -> tuple[list[CorporateAccount], int]:
    offset = (page - 1) * size

    count_q = select(func.count()).select_from(CorporateAccount)
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(CorporateAccount)
        .order_by(CorporateAccount.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()
    return list(rows), total


# ── Team Members ──


async def add_team_member(
    db: AsyncSession,
    company_id: UUID,
    payload: TeamMemberAddRequest,
    inviter_id: UUID,
) -> TeamMember:
    await get_company(db, company_id)

    existing = await db.execute(
        select(TeamMember).where(
            TeamMember.company_id == company_id,
            TeamMember.user_id == payload.user_id,
            TeamMember.is_active.is_(True),
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already an active member of this company.",
        )

    member = TeamMember(
        company_id=company_id,
        user_id=payload.user_id,
        role=payload.role,
        invited_by=inviter_id,
    )
    db.add(member)
    await db.flush()

    await audit(db, action=AuditAction.TEAM_MEMBER_ADDED, user_id=inviter_id, resource_type="team_member", resource_id=member.id)
    return member


async def remove_team_member(
    db: AsyncSession, company_id: UUID, user_id: UUID
) -> None:
    result = await db.execute(
        select(TeamMember).where(
            TeamMember.company_id == company_id,
            TeamMember.user_id == user_id,
            TeamMember.is_active.is_(True),
        )
    )
    member = result.scalar_one_or_none()
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active team member not found.",
        )
    if member.role == TeamRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot remove the company owner.",
        )
    member.is_active = False
    await db.flush()


async def list_team_members(
    db: AsyncSession, company_id: UUID, page: int = 1, size: int = 20
) -> tuple[list[TeamMember], int]:
    offset = (page - 1) * size

    base = TeamMember.company_id == company_id
    count_q = select(func.count()).select_from(TeamMember).where(base)
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(TeamMember)
        .where(base)
        .order_by(TeamMember.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()
    return list(rows), total


# ── Bulk Requests ──


async def create_bulk_request(
    db: AsyncSession,
    company_id: UUID,
    user_id: UUID,
    payload: BulkRequestCreateRequest,
) -> BulkRequest:
    await get_company(db, company_id)

    total_items = len(payload.items_data)
    discount = _calculate_volume_discount(total_items)

    bulk = BulkRequest(
        company_id=company_id,
        created_by=user_id,
        name=payload.name,
        description=payload.description,
        total_items=total_items,
        items_data=payload.items_data,
        volume_discount_pct=discount,
    )
    db.add(bulk)
    await db.flush()
    return bulk


async def get_bulk_request(db: AsyncSession, bulk_id: UUID) -> BulkRequest:
    result = await db.execute(
        select(BulkRequest).where(BulkRequest.id == bulk_id)
    )
    bulk = result.scalar_one_or_none()
    if bulk is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bulk request not found.",
        )
    return bulk


async def list_bulk_requests(
    db: AsyncSession, company_id: UUID, page: int = 1, size: int = 20
) -> tuple[list[BulkRequest], int]:
    offset = (page - 1) * size

    base = BulkRequest.company_id == company_id
    count_q = select(func.count()).select_from(BulkRequest).where(base)
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(BulkRequest)
        .where(base)
        .order_by(BulkRequest.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()
    return list(rows), total


async def submit_bulk_request(db: AsyncSession, bulk_id: UUID) -> BulkRequest:
    bulk = await get_bulk_request(db, bulk_id)
    if bulk.status != BulkRequestStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot submit bulk request in status {bulk.status.value}.",
        )
    bulk.status = BulkRequestStatus.SUBMITTED
    await db.flush()
    return bulk


# ── Invoices ──


async def generate_invoice(
    db: AsyncSession,
    company_id: UUID,
    period_start: datetime,
    period_end: datetime,
) -> Invoice:
    company = await get_company(db, company_id)

    completed_q = select(BulkRequest).where(
        BulkRequest.company_id == company_id,
        BulkRequest.status.in_([
            BulkRequestStatus.COMPLETED,
            BulkRequestStatus.PARTIAL,
        ]),
        BulkRequest.created_at >= period_start,
        BulkRequest.created_at <= period_end,
    )
    result = await db.execute(completed_q)
    requests = result.scalars().all()

    line_items: list[dict] = []
    subtotal = 0
    for req in requests:
        item_total = req.total_items * 1000
        discount_amount = int(item_total * req.volume_discount_pct)
        net = item_total - discount_amount
        line_items.append({
            "bulk_request_id": str(req.id),
            "name": req.name,
            "items": req.total_items,
            "gross_cents": item_total,
            "discount_cents": discount_amount,
            "net_cents": net,
        })
        subtotal += net

    total_discount = sum(li["discount_cents"] for li in line_items)
    total_cents = subtotal

    invoice_number = f"INV-{company.company_name[:3].upper()}-{uuid4().hex[:8].upper()}"

    invoice = Invoice(
        company_id=company_id,
        invoice_number=invoice_number,
        period_start=period_start,
        period_end=period_end,
        subtotal_cents=subtotal + total_discount,
        discount_cents=total_discount,
        tax_cents=0,
        total_cents=total_cents,
        due_date=period_end + timedelta(days=30),
        line_items=line_items,
    )
    db.add(invoice)
    await db.flush()
    return invoice


async def list_invoices(
    db: AsyncSession, company_id: UUID, page: int = 1, size: int = 20
) -> tuple[list[Invoice], int]:
    offset = (page - 1) * size

    base = Invoice.company_id == company_id
    count_q = select(func.count()).select_from(Invoice).where(base)
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(Invoice)
        .where(base)
        .order_by(Invoice.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()
    return list(rows), total


# ── Analytics ──


async def get_spend_analytics(db: AsyncSession, company_id: UUID) -> SpendAnalytics:
    await get_company(db, company_id)

    total_q = select(
        func.coalesce(func.sum(Invoice.total_cents), 0),
        func.count(Invoice.id),
    ).where(
        Invoice.company_id == company_id,
        Invoice.status == InvoiceStatus.PAID,
    )
    row = (await db.execute(total_q)).one()
    total_spent = row[0]
    txn_count = row[1]

    bulk_q = select(func.count(BulkRequest.id)).where(
        BulkRequest.company_id == company_id,
        BulkRequest.status == BulkRequestStatus.COMPLETED,
    )
    completed_count = (await db.execute(bulk_q)).scalar() or 0

    avg_delivery = 5.0 if completed_count > 0 else 0.0

    route_q = (
        select(
            BulkRequest.name,
            func.count(BulkRequest.id).label("cnt"),
        )
        .where(BulkRequest.company_id == company_id)
        .group_by(BulkRequest.name)
        .order_by(func.count(BulkRequest.id).desc())
        .limit(5)
    )
    routes_result = await db.execute(route_q)
    top_routes = [
        {"name": r[0], "count": r[1]} for r in routes_result.all()
    ]

    return SpendAnalytics(
        total_spent_cents=total_spent,
        transaction_count=txn_count,
        avg_delivery_days=avg_delivery,
        top_routes=top_routes,
    )
