import logging
import uuid
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import audit, AuditAction
from shared.events.kafka import get_producer
from shared.schemas.events import BaseEvent, FraudAlertEvent

from .models import (
    AMLScreening,
    AMLStatus,
    DeviceFingerprint,
    FraudCase,
    FraudCaseStatus,
    FraudCaseType,
    FraudSeverity,
    IPLog,
    VelocityRecord,
)
from .schemas import (
    AMLScreenRequest,
    DeviceFingerprintRequest,
    IPLogRequest,
    VelocityCheckRequest,
)

logger = logging.getLogger(__name__)

AML_THRESHOLD_CENTS = 100_000  # $1,000
HIGH_RISK_THRESHOLD_CENTS = 500_000  # $5,000
VELOCITY_WINDOW_DEFAULT = 60  # minutes
IP_ANOMALY_LOOKBACK_DAYS = 30
DEVICE_ANOMALY_LOOKBACK_DAYS = 7


# ---------------------------------------------------------------------------
# Device fingerprinting
# ---------------------------------------------------------------------------

async def record_device_fingerprint(
    db: AsyncSession, user_id: UUID, payload: DeviceFingerprintRequest
) -> DeviceFingerprint:
    now = datetime.now(timezone.utc)

    existing_q = select(DeviceFingerprint).where(
        DeviceFingerprint.user_id == user_id,
        DeviceFingerprint.fingerprint_hash == payload.fingerprint_hash,
        DeviceFingerprint.role_used == payload.role_used,
    )
    existing = (await db.execute(existing_q)).scalar_one_or_none()

    if existing:
        existing.last_seen_at = now
        existing.user_agent = payload.user_agent or existing.user_agent
        existing.platform = payload.platform or existing.platform
        existing.screen_resolution = payload.screen_resolution or existing.screen_resolution
        existing.timezone = payload.timezone or existing.timezone
        existing.language = payload.language or existing.language
        await db.flush()
        return existing

    fp = DeviceFingerprint(
        user_id=user_id,
        fingerprint_hash=payload.fingerprint_hash,
        user_agent=payload.user_agent,
        platform=payload.platform,
        screen_resolution=payload.screen_resolution,
        timezone=payload.timezone,
        language=payload.language,
        last_seen_at=now,
        role_used=payload.role_used,
    )
    db.add(fp)
    await db.flush()
    return fp


async def check_device_role_separation(
    db: AsyncSession, fingerprint_hash: str
) -> dict:
    q = select(DeviceFingerprint).where(
        DeviceFingerprint.fingerprint_hash == fingerprint_hash
    )
    records = (await db.execute(q)).scalars().all()

    roles_found: set[str] = set()
    user_ids: set[UUID] = set()
    for r in records:
        roles_found.add(r.role_used)
        user_ids.add(r.user_id)

    dual_role = {"TRAVELER", "REQUESTER"}.issubset(roles_found)

    return {
        "fingerprint_hash": fingerprint_hash,
        "roles_found": sorted(roles_found),
        "user_ids": sorted(user_ids, key=str),
        "is_violating": dual_role,
    }


# ---------------------------------------------------------------------------
# IP monitoring
# ---------------------------------------------------------------------------

async def record_ip_log(
    db: AsyncSession, user_id: UUID, payload: IPLogRequest
) -> IPLog:
    log = IPLog(
        user_id=user_id,
        ip_address=payload.ip_address,
        country=payload.country,
        city=payload.city,
        is_vpn=payload.is_vpn,
        is_proxy=payload.is_proxy,
        action=payload.action,
    )
    db.add(log)
    await db.flush()
    return log


async def detect_ip_anomaly(db: AsyncSession, user_id: UUID) -> dict:
    cutoff = datetime.now(timezone.utc) - timedelta(days=IP_ANOMALY_LOOKBACK_DAYS)
    anomalies: list[str] = []

    history_q = select(IPLog).where(
        IPLog.user_id == user_id,
        IPLog.created_at >= cutoff,
    ).order_by(IPLog.created_at.desc())
    logs = (await db.execute(history_q)).scalars().all()

    if not logs:
        return {
            "user_id": user_id,
            "is_anomalous": False,
            "usual_countries": [],
            "current_countries": [],
            "vpn_usage_detected": False,
            "anomalies": [],
        }

    country_counts: dict[str, int] = {}
    vpn_detected = False
    for log in logs:
        if log.country:
            country_counts[log.country] = country_counts.get(log.country, 0) + 1
        if log.is_vpn or log.is_proxy:
            vpn_detected = True

    total = sum(country_counts.values())
    usual_countries = [
        c for c, n in country_counts.items() if n / total >= 0.2
    ] if total > 0 else []

    recent_logs = logs[:5]
    current_countries = list({l.country for l in recent_logs if l.country})

    new_countries = [c for c in current_countries if c not in usual_countries]
    if new_countries:
        anomalies.append(f"Login from unusual country: {', '.join(new_countries)}")

    if vpn_detected:
        anomalies.append("VPN or proxy usage detected")

    rapid_country_q = select(IPLog).where(
        IPLog.user_id == user_id,
        IPLog.created_at >= datetime.now(timezone.utc) - timedelta(hours=24),
    ).order_by(IPLog.created_at.desc())
    recent_24h = (await db.execute(rapid_country_q)).scalars().all()
    countries_24h = {l.country for l in recent_24h if l.country}
    if len(countries_24h) > 2:
        anomalies.append(
            f"Impossible travel: {len(countries_24h)} countries in 24h"
        )

    return {
        "user_id": user_id,
        "is_anomalous": len(anomalies) > 0,
        "usual_countries": usual_countries,
        "current_countries": current_countries,
        "vpn_usage_detected": vpn_detected,
        "anomalies": anomalies,
    }


# ---------------------------------------------------------------------------
# Velocity checks
# ---------------------------------------------------------------------------

async def check_velocity(
    db: AsyncSession,
    user_id: UUID,
    action_type: str,
    window_minutes: int = VELOCITY_WINDOW_DEFAULT,
    max_count: int = 10,
) -> dict:
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(minutes=window_minutes)

    count_q = select(func.count()).select_from(VelocityRecord).where(
        VelocityRecord.user_id == user_id,
        VelocityRecord.action_type == action_type,
        VelocityRecord.window_start >= window_start,
    )
    current_count = (await db.execute(count_q)).scalar() or 0

    record = VelocityRecord(
        user_id=user_id,
        action_type=action_type,
        window_start=window_start,
        window_end=now,
        count=1,
    )
    db.add(record)
    await db.flush()

    exceeded = current_count >= max_count

    if exceeded:
        try:
            producer = await get_producer()
            await producer.publish(
                "fraud.events",
                FraudAlertEvent(
                    timestamp=now,
                    user_id=user_id,
                    alert_type="VELOCITY_ABUSE",
                    risk_score=80.0,
                    details=f"Velocity exceeded: {current_count}/{max_count} "
                            f"{action_type} in {window_minutes}min",
                ),
            )
        except Exception:
            logger.exception("Failed to publish velocity alert event")
        await audit(db, action=AuditAction.FRAUD_ALERT_TRIGGERED, user_id=user_id, resource_type="fraud_alert", detail="type=VELOCITY_ABUSE")

    return {
        "user_id": user_id,
        "action_type": action_type,
        "window_minutes": window_minutes,
        "current_count": current_count + 1,
        "max_count": max_count,
        "exceeded": exceeded,
    }


# ---------------------------------------------------------------------------
# AML screening
# ---------------------------------------------------------------------------

async def screen_aml(
    db: AsyncSession, user_id: UUID, payload: AMLScreenRequest
) -> AMLScreening:
    risk_indicators: dict = {}
    screening_status = AMLStatus.CLEARED

    if payload.amount_cents >= HIGH_RISK_THRESHOLD_CENTS:
        risk_indicators["high_value"] = True
        screening_status = AMLStatus.FLAGGED
    elif payload.amount_cents >= AML_THRESHOLD_CENTS:
        risk_indicators["above_threshold"] = True
        screening_status = AMLStatus.PENDING

    thirty_days_ago = datetime.now(timezone.utc) - timedelta(days=30)
    volume_q = select(func.sum(AMLScreening.amount_cents)).where(
        AMLScreening.user_id == user_id,
        AMLScreening.created_at >= thirty_days_ago,
    )
    monthly_volume = (await db.execute(volume_q)).scalar() or 0
    total_with_current = monthly_volume + payload.amount_cents

    if total_with_current >= 1_000_000:
        risk_indicators["monthly_volume_exceeded_10k"] = True
        screening_status = AMLStatus.FLAGGED

    count_q = select(func.count()).select_from(AMLScreening).where(
        AMLScreening.user_id == user_id,
        AMLScreening.created_at >= thirty_days_ago,
    )
    tx_count = (await db.execute(count_q)).scalar() or 0
    if tx_count >= 50:
        risk_indicators["high_frequency"] = True
        if screening_status == AMLStatus.CLEARED:
            screening_status = AMLStatus.PENDING

    structuring_q = select(func.count()).select_from(AMLScreening).where(
        AMLScreening.user_id == user_id,
        AMLScreening.amount_cents >= 90_000,
        AMLScreening.amount_cents < AML_THRESHOLD_CENTS,
        AMLScreening.created_at >= thirty_days_ago,
    )
    near_threshold_count = (await db.execute(structuring_q)).scalar() or 0
    if near_threshold_count >= 3:
        risk_indicators["possible_structuring"] = True
        screening_status = AMLStatus.FLAGGED

    screening = AMLScreening(
        user_id=user_id,
        transaction_id=payload.transaction_id,
        amount_cents=payload.amount_cents,
        currency=payload.currency,
        screening_status=screening_status,
        risk_indicators=risk_indicators or None,
    )
    db.add(screening)
    await db.flush()

    if screening_status in (AMLStatus.FLAGGED, AMLStatus.BLOCKED):
        try:
            producer = await get_producer()
            await producer.publish(
                "fraud.events",
                FraudAlertEvent(
                    timestamp=datetime.now(timezone.utc),
                    user_id=user_id,
                    alert_type="AML_FLAG",
                    risk_score=90.0 if screening_status == AMLStatus.BLOCKED else 70.0,
                    details=f"AML screening {screening_status.value}: "
                            f"${payload.amount_cents / 100:.2f} {payload.currency}",
                ),
            )
        except Exception:
            logger.exception("Failed to publish AML alert event")
        await audit(db, action=AuditAction.FRAUD_ALERT_TRIGGERED, user_id=user_id, resource_type="fraud_alert", detail="type=AML_FLAG")

    return screening


# ---------------------------------------------------------------------------
# Collusion detection
# ---------------------------------------------------------------------------

async def detect_collusion(db: AsyncSession, user_id: UUID) -> dict:
    device_q = select(DeviceFingerprint).where(
        DeviceFingerprint.user_id == user_id
    )
    user_devices = (await db.execute(device_q)).scalars().all()
    user_hashes = {d.fingerprint_hash for d in user_devices}

    shared_devices: list[dict] = []
    for h in user_hashes:
        others_q = select(DeviceFingerprint).where(
            DeviceFingerprint.fingerprint_hash == h,
            DeviceFingerprint.user_id != user_id,
        )
        others = (await db.execute(others_q)).scalars().all()
        for o in others:
            shared_devices.append({
                "fingerprint_hash": h,
                "other_user_id": str(o.user_id),
                "other_role": o.role_used,
            })

    ip_q = select(IPLog).where(IPLog.user_id == user_id)
    user_ips = (await db.execute(ip_q)).scalars().all()
    user_ip_set = {ip.ip_address for ip in user_ips}

    shared_ips: list[dict] = []
    for ip_addr in user_ip_set:
        others_q = select(IPLog).where(
            IPLog.ip_address == ip_addr,
            IPLog.user_id != user_id,
        )
        others = (await db.execute(others_q)).scalars().all()
        seen_users: set[UUID] = set()
        for o in others:
            if o.user_id not in seen_users:
                shared_ips.append({
                    "ip_address": ip_addr,
                    "other_user_id": str(o.user_id),
                    "action": o.action,
                })
                seen_users.add(o.user_id)

    is_colluding = len(shared_devices) > 0 and len(shared_ips) > 0

    return {
        "user_id": user_id,
        "is_colluding": is_colluding,
        "shared_devices": shared_devices,
        "shared_ips": shared_ips,
        "shared_payment_methods": [],
    }


# ---------------------------------------------------------------------------
# Account takeover detection
# ---------------------------------------------------------------------------

async def detect_account_takeover(db: AsyncSession, user_id: UUID) -> dict:
    anomalies: list[str] = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=DEVICE_ANOMALY_LOOKBACK_DAYS)

    recent_devices_q = select(DeviceFingerprint).where(
        DeviceFingerprint.user_id == user_id,
        DeviceFingerprint.last_seen_at >= cutoff,
    )
    recent_devices = (await db.execute(recent_devices_q)).scalars().all()

    all_devices_q = select(func.count(func.distinct(
        DeviceFingerprint.fingerprint_hash
    ))).where(DeviceFingerprint.user_id == user_id)
    total_devices = (await db.execute(all_devices_q)).scalar() or 0

    recent_unique = len({d.fingerprint_hash for d in recent_devices})
    if recent_unique > 3:
        anomalies.append(
            f"Multiple new devices detected: {recent_unique} in last "
            f"{DEVICE_ANOMALY_LOOKBACK_DAYS} days"
        )

    if total_devices > 0 and recent_unique > total_devices * 0.5:
        anomalies.append(
            "Majority of known devices appeared recently — possible takeover"
        )

    ip_anomaly = await detect_ip_anomaly(db, user_id)
    if ip_anomaly["is_anomalous"]:
        anomalies.extend(ip_anomaly["anomalies"])

    recent_logins_q = select(IPLog).where(
        IPLog.user_id == user_id,
        IPLog.action == "login",
        IPLog.created_at >= datetime.now(timezone.utc) - timedelta(hours=1),
    )
    recent_logins = (await db.execute(recent_logins_q)).scalars().all()
    if len(recent_logins) >= 5:
        anomalies.append(
            f"Excessive login attempts: {len(recent_logins)} in last hour"
        )

    return {
        "user_id": user_id,
        "is_suspicious": len(anomalies) > 0,
        "anomalies": anomalies,
    }


# ---------------------------------------------------------------------------
# Comprehensive risk assessment
# ---------------------------------------------------------------------------

async def assess_user_risk(db: AsyncSession, user_id: UUID) -> dict:
    risk_factors: list[dict] = []
    total_risk = 0.0

    device_q = select(DeviceFingerprint).where(
        DeviceFingerprint.user_id == user_id
    )
    devices = (await db.execute(device_q)).scalars().all()
    hashes = {d.fingerprint_hash for d in devices}
    for h in hashes:
        sep = await check_device_role_separation(db, h)
        if sep["is_violating"]:
            risk_factors.append({
                "factor": "device_role_violation",
                "weight": 25.0,
                "detail": f"Device {h[:8]}… used as both Traveler and Requester",
            })
            total_risk += 25.0
            break

    ip_anomaly = await detect_ip_anomaly(db, user_id)
    if ip_anomaly["is_anomalous"]:
        weight = min(len(ip_anomaly["anomalies"]) * 10.0, 30.0)
        risk_factors.append({
            "factor": "ip_anomaly",
            "weight": weight,
            "detail": "; ".join(ip_anomaly["anomalies"]),
        })
        total_risk += weight

    flagged_q = select(func.count()).select_from(AMLScreening).where(
        AMLScreening.user_id == user_id,
        AMLScreening.screening_status.in_([AMLStatus.FLAGGED, AMLStatus.BLOCKED]),
    )
    flagged_count = (await db.execute(flagged_q)).scalar() or 0
    if flagged_count > 0:
        weight = min(flagged_count * 15.0, 30.0)
        risk_factors.append({
            "factor": "aml_flags",
            "weight": weight,
            "detail": f"{flagged_count} flagged/blocked AML screening(s)",
        })
        total_risk += weight

    collusion = await detect_collusion(db, user_id)
    if collusion["is_colluding"]:
        risk_factors.append({
            "factor": "collusion_detected",
            "weight": 30.0,
            "detail": (
                f"{len(collusion['shared_devices'])} shared device(s), "
                f"{len(collusion['shared_ips'])} shared IP(s)"
            ),
        })
        total_risk += 30.0

    open_cases_q = select(func.count()).select_from(FraudCase).where(
        FraudCase.user_id == user_id,
        FraudCase.status.in_([FraudCaseStatus.OPEN, FraudCaseStatus.INVESTIGATING]),
    )
    open_cases = (await db.execute(open_cases_q)).scalar() or 0
    if open_cases > 0:
        weight = min(open_cases * 10.0, 20.0)
        risk_factors.append({
            "factor": "open_fraud_cases",
            "weight": weight,
            "detail": f"{open_cases} open/investigating fraud case(s)",
        })
        total_risk += weight

    total_risk = min(total_risk, 100.0)

    if total_risk >= 80:
        action = "BLOCK"
    elif total_risk >= 60:
        action = "REVIEW_REQUIRED"
    elif total_risk >= 30:
        action = "MONITOR"
    else:
        action = "ALLOW"

    return {
        "user_id": user_id,
        "overall_risk": round(total_risk, 2),
        "risk_factors": risk_factors,
        "recommended_action": action,
    }


# ---------------------------------------------------------------------------
# Fraud case management
# ---------------------------------------------------------------------------

async def create_fraud_case(
    db: AsyncSession,
    user_id: UUID,
    case_type: FraudCaseType,
    severity: FraudSeverity,
    evidence: dict,
) -> FraudCase:
    auto_action: str | None = None
    if severity == FraudSeverity.CRITICAL:
        auto_action = "account_suspended"
    elif severity == FraudSeverity.HIGH:
        auto_action = "transactions_paused"

    case = FraudCase(
        user_id=user_id,
        case_type=case_type,
        severity=severity,
        evidence=evidence,
        auto_action_taken=auto_action,
    )
    db.add(case)
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "fraud.events",
            FraudAlertEvent(
                timestamp=datetime.now(timezone.utc),
                user_id=user_id,
                alert_type=case_type.value,
                risk_score={"LOW": 25, "MEDIUM": 50, "HIGH": 75, "CRITICAL": 100}[
                    severity.value
                ],
                details=f"Fraud case created: {case_type.value} / {severity.value}",
            ),
        )
    except Exception:
        logger.exception("Failed to publish fraud case event")

    await audit(db, action=AuditAction.FRAUD_CASE_OPENED, user_id=user_id, resource_type="fraud_case", resource_id=case.id)
    return case


async def list_fraud_cases(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    status_filter: FraudCaseStatus | None = None,
    severity_filter: FraudSeverity | None = None,
) -> tuple[list[FraudCase], int]:
    base = select(FraudCase)
    count_base = select(func.count()).select_from(FraudCase)

    if status_filter is not None:
        base = base.where(FraudCase.status == status_filter)
        count_base = count_base.where(FraudCase.status == status_filter)

    if severity_filter is not None:
        base = base.where(FraudCase.severity == severity_filter)
        count_base = count_base.where(FraudCase.severity == severity_filter)

    total = (await db.execute(count_base)).scalar() or 0
    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(FraudCase.created_at.desc())
            .offset(offset)
            .limit(size)
        )
    ).scalars().all()

    return list(rows), total


async def get_fraud_case_or_404(
    db: AsyncSession, case_id: UUID
) -> FraudCase:
    result = await db.execute(
        select(FraudCase).where(FraudCase.id == case_id)
    )
    case = result.scalar_one_or_none()
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fraud case not found.",
        )
    return case


async def update_fraud_case(
    db: AsyncSession,
    case_id: UUID,
    case_status: FraudCaseStatus | None = None,
    notes: str | None = None,
    investigator_id: UUID | None = None,
) -> FraudCase:
    case = await get_fraud_case_or_404(db, case_id)

    if case_status is not None:
        case.status = case_status
        if case_status in (FraudCaseStatus.CONFIRMED, FraudCaseStatus.DISMISSED):
            case.resolved_at = datetime.now(timezone.utc)

    if notes is not None:
        case.notes = notes

    if investigator_id is not None:
        case.investigator_id = investigator_id

    await db.flush()
    return case


# ---------------------------------------------------------------------------
# User risk history
# ---------------------------------------------------------------------------

async def get_user_risk_history(db: AsyncSession, user_id: UUID) -> dict:
    fp_q = select(DeviceFingerprint).where(
        DeviceFingerprint.user_id == user_id
    ).order_by(DeviceFingerprint.created_at.desc()).limit(50)
    fingerprints = (await db.execute(fp_q)).scalars().all()

    ip_q = select(IPLog).where(
        IPLog.user_id == user_id
    ).order_by(IPLog.created_at.desc()).limit(50)
    ip_logs = (await db.execute(ip_q)).scalars().all()

    aml_q = select(AMLScreening).where(
        AMLScreening.user_id == user_id
    ).order_by(AMLScreening.created_at.desc()).limit(50)
    aml_screenings = (await db.execute(aml_q)).scalars().all()

    case_q = select(FraudCase).where(
        FraudCase.user_id == user_id
    ).order_by(FraudCase.created_at.desc()).limit(50)
    fraud_cases = (await db.execute(case_q)).scalars().all()

    return {
        "user_id": user_id,
        "device_fingerprints": list(fingerprints),
        "ip_logs": list(ip_logs),
        "aml_screenings": list(aml_screenings),
        "fraud_cases": list(fraud_cases),
    }
