import logging
import math
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import audit, AuditAction
from shared.events.kafka import get_producer
from shared.schemas.events import InsuranceClaimEvent

from .models import (
    ClaimStatus,
    InsuranceClaim,
    InsurancePolicy,
    PolicyStatus,
    PolicyType,
    PremiumCalculation,
)
from .schemas import ClaimCreateRequest, PolicyCreateRequest

logger = logging.getLogger(__name__)

BASE_PREMIUM_RATE = 0.02

ROUTE_MULTIPLIERS: dict[str, float] = {
    "same_country": 0.8,
    "same_continent": 1.0,
    "cross_continent": 1.5,
    "high_risk": 2.0,
}

TRUST_DISCOUNTS: dict[str, float] = {
    "NEW": 0.0,
    "VERIFIED": 0.10,
    "TRUSTED": 0.20,
    "ELITE": 0.30,
}

HIGH_RISK_KEYWORDS = {"nigeria", "venezuela", "syria", "iran", "north korea", "yemen"}
CONTINENT_MAP: dict[str, str] = {
    "us": "NA", "usa": "NA", "united states": "NA", "canada": "NA", "mexico": "NA",
    "uk": "EU", "united kingdom": "EU", "germany": "EU", "france": "EU", "spain": "EU",
    "italy": "EU", "netherlands": "EU", "poland": "EU", "portugal": "EU",
    "india": "AS", "china": "AS", "japan": "AS", "south korea": "AS", "singapore": "AS",
    "thailand": "AS", "vietnam": "AS", "indonesia": "AS", "malaysia": "AS",
    "australia": "OC", "new zealand": "OC",
    "brazil": "SA", "argentina": "SA", "colombia": "SA", "chile": "SA", "peru": "SA",
    "south africa": "AF", "kenya": "AF", "egypt": "AF", "morocco": "AF",
    "uae": "ME", "saudi arabia": "ME", "qatar": "ME", "turkey": "ME",
}


def _get_continent(location: str) -> str | None:
    normalized = location.strip().lower()
    return CONTINENT_MAP.get(normalized)


def _route_multiplier(origin: str, destination: str) -> float:
    origin_lower = origin.strip().lower()
    dest_lower = destination.strip().lower()

    if origin_lower in HIGH_RISK_KEYWORDS or dest_lower in HIGH_RISK_KEYWORDS:
        return ROUTE_MULTIPLIERS["high_risk"]

    if origin_lower == dest_lower:
        return ROUTE_MULTIPLIERS["same_country"]

    origin_cont = _get_continent(origin)
    dest_cont = _get_continent(destination)

    if origin_cont and dest_cont:
        if origin_cont == dest_cont:
            return ROUTE_MULTIPLIERS["same_continent"]
        return ROUTE_MULTIPLIERS["cross_continent"]

    return ROUTE_MULTIPLIERS["cross_continent"]


def calculate_premium(
    item_value_cents: int,
    route_origin: str,
    route_destination: str,
    trust_tier: str,
) -> dict:
    base_rate = BASE_PREMIUM_RATE
    route_mult = _route_multiplier(route_origin, route_destination)
    discount = TRUST_DISCOUNTS.get(trust_tier.upper(), 0.0)

    raw_premium = item_value_cents * base_rate * route_mult
    discounted = raw_premium * (1 - discount)
    premium_cents = max(math.ceil(discounted), 1)
    coverage_cents = item_value_cents

    return {
        "base_rate": base_rate,
        "route_multiplier": route_mult,
        "trust_discount": discount,
        "premium_cents": premium_cents,
        "coverage_cents": coverage_cents,
    }


async def create_policy(
    db: AsyncSession,
    user_id: UUID,
    payload: PolicyCreateRequest,
) -> InsurancePolicy:
    calc = calculate_premium(
        payload.item_value_cents,
        payload.route_origin,
        payload.route_destination,
        "NEW",
    )

    premium = calc["premium_cents"]
    coverage = calc["coverage_cents"]

    if payload.policy_type == PolicyType.SUPPLEMENTAL:
        premium = math.ceil(premium * 1.5)
        coverage = math.ceil(coverage * 2.0)

    calc_record = PremiumCalculation(
        item_value_cents=payload.item_value_cents,
        route_origin=payload.route_origin,
        route_destination=payload.route_destination,
        trust_tier="NEW",
        base_rate=calc["base_rate"],
        route_multiplier=calc["route_multiplier"],
        trust_discount=calc["trust_discount"],
        final_premium_cents=premium,
    )
    db.add(calc_record)

    policy = InsurancePolicy(
        transaction_id=payload.transaction_id,
        user_id=user_id,
        policy_type=payload.policy_type,
        item_value_cents=payload.item_value_cents,
        premium_cents=premium,
        coverage_amount_cents=coverage,
        route_risk_factor=calc["route_multiplier"],
        trust_tier_discount=calc["trust_discount"],
        status=PolicyStatus.ACTIVE,
        expires_at=datetime.now(timezone.utc) + timedelta(days=90),
    )
    db.add(policy)
    await db.flush()

    await audit(db, action=AuditAction.INSURANCE_POLICY_CREATED, user_id=user_id, resource_type="policy", resource_id=policy.id)
    return policy


async def get_policy(db: AsyncSession, policy_id: UUID) -> InsurancePolicy:
    result = await db.execute(
        select(InsurancePolicy).where(InsurancePolicy.id == policy_id)
    )
    policy = result.scalar_one_or_none()
    if policy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Insurance policy not found.",
        )
    return policy


async def list_user_policies(
    db: AsyncSession,
    user_id: UUID,
    page: int = 1,
    size: int = 20,
) -> tuple[list[InsurancePolicy], int]:
    offset = (page - 1) * size

    count_q = (
        select(func.count())
        .select_from(InsurancePolicy)
        .where(InsurancePolicy.user_id == user_id)
    )
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(InsurancePolicy)
        .where(InsurancePolicy.user_id == user_id)
        .order_by(InsurancePolicy.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()

    return list(rows), total


async def file_claim(
    db: AsyncSession,
    claimant_id: UUID,
    payload: ClaimCreateRequest,
) -> InsuranceClaim:
    policy = await get_policy(db, payload.policy_id)

    if policy.status != PolicyStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot file claim against policy in status {policy.status.value}.",
        )

    if payload.amount_requested_cents > policy.coverage_amount_cents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Claim amount exceeds policy coverage.",
        )

    claim = InsuranceClaim(
        policy_id=policy.id,
        claimant_id=claimant_id,
        reason=payload.reason,
        amount_requested_cents=payload.amount_requested_cents,
        status=ClaimStatus.FILED,
    )
    db.add(claim)
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "insurance.events",
            InsuranceClaimEvent(
                timestamp=datetime.now(timezone.utc),
                claim_id=claim.id,
                policy_id=policy.id,
                transaction_id=policy.transaction_id,
                amount_cents=payload.amount_requested_cents,
            ),
        )
    except Exception:
        logger.exception("Failed to publish InsuranceClaimEvent")

    await audit(db, action=AuditAction.INSURANCE_CLAIM_FILED, user_id=claimant_id, resource_type="claim", resource_id=claim.id)
    return claim


async def get_claim(db: AsyncSession, claim_id: UUID) -> InsuranceClaim:
    result = await db.execute(
        select(InsuranceClaim).where(InsuranceClaim.id == claim_id)
    )
    claim = result.scalar_one_or_none()
    if claim is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Insurance claim not found.",
        )
    return claim


async def review_claim(
    db: AsyncSession,
    claim_id: UUID,
    approved: bool,
    amount_approved_cents: int | None = None,
    reviewer_notes: str | None = None,
) -> InsuranceClaim:
    claim = await get_claim(db, claim_id)

    if claim.status not in (ClaimStatus.FILED, ClaimStatus.UNDER_REVIEW):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot review claim in status {claim.status.value}.",
        )

    claim.status = ClaimStatus.APPROVED if approved else ClaimStatus.DENIED
    claim.amount_approved_cents = amount_approved_cents if approved else None
    claim.reviewer_notes = reviewer_notes
    claim.reviewed_at = datetime.now(timezone.utc)

    await db.flush()
    return claim


async def list_claims(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    status_filter: str | None = None,
) -> tuple[list[InsuranceClaim], int]:
    offset = (page - 1) * size

    base = select(InsuranceClaim)
    count_base = select(func.count()).select_from(InsuranceClaim)

    if status_filter:
        try:
            filter_status = ClaimStatus(status_filter)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid claim status: {status_filter}",
            )
        base = base.where(InsuranceClaim.status == filter_status)
        count_base = count_base.where(InsuranceClaim.status == filter_status)

    total = (await db.execute(count_base)).scalar() or 0

    rows_q = (
        base.order_by(InsuranceClaim.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()

    return list(rows), total
