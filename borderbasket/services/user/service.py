import logging
from datetime import datetime, timezone
from uuid import UUID

import pyotp
from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.models import (
    DocumentStatus,
    DocumentType,
    KYCStatus,
    TrustTier,
    User,
    UserDocument,
)
from services.user.schemas import TrustFactor
from shared.audit import audit, AuditAction
from shared.events.kafka import get_producer
from shared.s3 import upload_file
from shared.schemas.events import (
    TrustScoreChangedEvent,
    UserRegisteredEvent,
    UserVerifiedEvent,
)
from shared.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)

logger = logging.getLogger(__name__)

TRUST_SCORE_KYC_APPROVED = 20
TRUST_SCORE_EMAIL_VERIFIED = 10
TRUST_SCORE_PHONE_ADDED = 10
TRUST_SCORE_PROFILE_COMPLETE = 10
TRUST_SCORE_2FA_ENABLED = 15
TRUST_SCORE_DOCUMENT_APPROVED = 5


def compute_trust_tier(score: int) -> TrustTier:
    if score >= 91:
        return TrustTier.ELITE
    if score >= 71:
        return TrustTier.TRUSTED
    if score >= 41:
        return TrustTier.VERIFIED
    return TrustTier.NEW


async def register_user(
    db: AsyncSession,
    email: str,
    password: str,
    full_name: str,
    phone: str | None = None,
) -> tuple[User, str, str]:
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise ValueError("A user with this email already exists")

    if phone:
        phone_exists = await db.execute(select(User).where(User.phone == phone))
        if phone_exists.scalar_one_or_none() is not None:
            raise ValueError("A user with this phone number already exists")

    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        phone=phone,
    )
    db.add(user)
    await db.flush()

    access_token = create_access_token(user.id)
    refresh_token = create_refresh_token(user.id)

    try:
        producer = await get_producer()
        await producer.publish(
            "user-events",
            UserRegisteredEvent(
                user_id=user.id,
                email=user.email,
                timestamp=datetime.now(timezone.utc),
            ),
        )
    except Exception:
        logger.exception("Failed to publish UserRegisteredEvent for user %s", user.id)

    await audit(db, action=AuditAction.USER_REGISTERED, user_id=user.id, resource_type="user", resource_id=user.id, detail=f"email={email}")
    return user, access_token, refresh_token


async def authenticate(db: AsyncSession, email: str, password: str) -> tuple[User, str, str]:
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(password, user.password_hash):
        raise ValueError("Invalid email or password")

    if not user.is_active:
        raise ValueError("Account is deactivated")

    access_token = create_access_token(user.id)
    refresh_token = create_refresh_token(user.id)
    await audit(db, action=AuditAction.USER_LOGGED_IN, user_id=user.id, resource_type="user", resource_id=user.id, detail=f"email={email}")
    return user, access_token, refresh_token


async def refresh_tokens(db: AsyncSession, refresh_token: str) -> tuple[str, str]:
    payload = decode_token(refresh_token)
    if payload.get("type") != "refresh":
        raise ValueError("Invalid token type: expected refresh token")

    user_id = UUID(payload["sub"])
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None:
        raise ValueError("User not found")
    if not user.is_active:
        raise ValueError("Account is deactivated")

    new_access = create_access_token(user.id)
    new_refresh = create_refresh_token(user.id)
    await audit(db, action=AuditAction.USER_TOKEN_REFRESHED, user_id=user.id, resource_type="user", resource_id=user.id)
    return new_access, new_refresh


async def get_user_by_id(db: AsyncSession, user_id: UUID) -> User | None:
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def update_user(
    db: AsyncSession,
    user: User,
    full_name: str | None = None,
    date_of_birth=None,
    country: str | None = None,
) -> User:
    if full_name is not None:
        user.full_name = full_name
    if date_of_birth is not None:
        user.date_of_birth = date_of_birth
    if country is not None:
        user.country = country
    await db.flush()
    await db.refresh(user)
    await audit(db, action=AuditAction.PROFILE_UPDATED, user_id=user.id, resource_type="user", resource_id=user.id, detail=f"fields={'full_name' if full_name else ''} {'country' if country else ''} {'dob' if date_of_birth else ''}".strip())
    return user


async def upload_kyc_document(
    db: AsyncSession,
    user: User,
    file: UploadFile,
    document_type: DocumentType,
) -> UserDocument:
    contents = await file.read()
    s3_key = await upload_file(
        data=contents,
        filename=file.filename or "document.bin",
        content_type=file.content_type or "application/octet-stream",
        folder=f"kyc/{user.id}",
    )

    doc = UserDocument(
        user_id=user.id,
        document_type=document_type,
        s3_key=s3_key,
        status=DocumentStatus.PENDING,
    )
    db.add(doc)
    await db.flush()

    if user.kyc_status == KYCStatus.PENDING:
        user.kyc_status = KYCStatus.SUBMITTED
        await db.flush()

    await db.refresh(doc)
    await audit(db, action=AuditAction.KYC_UPLOADED, user_id=user.id, resource_type="kyc_document", resource_id=doc.id, detail=f"type={document_type.value}")
    return doc


async def update_kyc_status(
    db: AsyncSession,
    user: User,
    new_status: KYCStatus,
) -> User:
    old_status = user.kyc_status
    user.kyc_status = new_status
    await db.flush()

    if new_status == KYCStatus.APPROVED and old_status != KYCStatus.APPROVED:
        await _add_trust_score(db, user, TRUST_SCORE_KYC_APPROVED)

        try:
            producer = await get_producer()
            await producer.publish(
                "user-events",
                UserVerifiedEvent(
                    user_id=user.id,
                    kyc_status=new_status.value,
                    timestamp=datetime.now(timezone.utc),
                ),
            )
        except Exception:
            logger.exception("Failed to publish UserVerifiedEvent for user %s", user.id)

    await db.refresh(user)
    return user


async def _add_trust_score(db: AsyncSession, user: User, points: int) -> None:
    old_score = user.trust_score
    new_score = min(old_score + points, 100)
    user.trust_score = new_score
    user.trust_tier = compute_trust_tier(new_score)
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "user-events",
            TrustScoreChangedEvent(
                user_id=user.id,
                old_score=old_score,
                new_score=new_score,
                tier=user.trust_tier.value,
                timestamp=datetime.now(timezone.utc),
            ),
        )
    except Exception:
        logger.exception("Failed to publish TrustScoreChangedEvent for user %s", user.id)


def _build_trust_factors(user: User) -> list[TrustFactor]:
    return [
        TrustFactor(
            factor="KYC Approved",
            points=TRUST_SCORE_KYC_APPROVED,
            achieved=user.kyc_status == KYCStatus.APPROVED,
        ),
        TrustFactor(
            factor="Email Verified",
            points=TRUST_SCORE_EMAIL_VERIFIED,
            achieved=user.is_active,
        ),
        TrustFactor(
            factor="Phone Number Added",
            points=TRUST_SCORE_PHONE_ADDED,
            achieved=user.phone is not None,
        ),
        TrustFactor(
            factor="Profile Complete",
            points=TRUST_SCORE_PROFILE_COMPLETE,
            achieved=(
                user.full_name is not None
                and user.date_of_birth is not None
                and user.country is not None
            ),
        ),
        TrustFactor(
            factor="Two-Factor Auth Enabled",
            points=TRUST_SCORE_2FA_ENABLED,
            achieved=user.is_2fa_enabled,
        ),
        TrustFactor(
            factor="Document Verified",
            points=TRUST_SCORE_DOCUMENT_APPROVED,
            achieved=any(
                doc.status == DocumentStatus.APPROVED for doc in (user.documents or [])
            ),
        ),
    ]


async def update_trust_score(db: AsyncSession, user: User) -> User:
    factors = _build_trust_factors(user)
    old_score = user.trust_score
    new_score = min(sum(f.points for f in factors if f.achieved), 100)
    user.trust_score = new_score
    user.trust_tier = compute_trust_tier(new_score)
    await db.flush()

    if new_score != old_score:
        try:
            producer = await get_producer()
            await producer.publish(
                "user-events",
                TrustScoreChangedEvent(
                    user_id=user.id,
                    old_score=old_score,
                    new_score=new_score,
                    tier=user.trust_tier.value,
                    timestamp=datetime.now(timezone.utc),
                ),
            )
        except Exception:
            logger.exception("Failed to publish TrustScoreChangedEvent for user %s", user.id)

    await db.refresh(user)
    return user


def get_trust_score_breakdown(user: User) -> tuple[int, TrustTier, list[TrustFactor]]:
    factors = _build_trust_factors(user)
    return user.trust_score, user.trust_tier, factors


async def setup_2fa(db: AsyncSession, user: User) -> tuple[str, str]:
    secret = pyotp.random_base32()
    user.totp_secret = secret
    await db.flush()

    totp = pyotp.TOTP(secret)
    provisioning_uri = totp.provisioning_uri(
        name=user.email,
        issuer_name="BorderBasket",
    )
    await audit(db, action=AuditAction.USER_2FA_SETUP, user_id=user.id, resource_type="user", resource_id=user.id)
    return secret, provisioning_uri


async def verify_2fa(db: AsyncSession, user: User, code: str) -> bool:
    if not user.totp_secret:
        raise ValueError("2FA has not been set up for this account")

    totp = pyotp.TOTP(user.totp_secret)
    if not totp.verify(code, valid_window=1):
        raise ValueError("Invalid 2FA code")

    if not user.is_2fa_enabled:
        user.is_2fa_enabled = True
        await db.flush()
        await _add_trust_score(db, user, TRUST_SCORE_2FA_ENABLED)

    await audit(db, action=AuditAction.USER_2FA_VERIFIED, user_id=user.id, resource_type="user", resource_id=user.id)
    return True
