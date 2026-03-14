import enum
import uuid
from datetime import date

from sqlalchemy import Boolean, Date, Enum, ForeignKey, Integer, String
from shared.models.base import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.models.base import Base, TimestampMixin


class KYCStatus(str, enum.Enum):
    PENDING = "PENDING"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class TrustTier(str, enum.Enum):
    NEW = "NEW"
    VERIFIED = "VERIFIED"
    TRUSTED = "TRUSTED"
    ELITE = "ELITE"


class DocumentType(str, enum.Enum):
    PASSPORT = "PASSPORT"
    NATIONAL_ID = "NATIONAL_ID"
    SELFIE = "SELFIE"


class DocumentStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class User(Base, TimestampMixin):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    profile_photo_key: Mapped[str | None] = mapped_column(String(512), nullable=True)

    kyc_status: Mapped[KYCStatus] = mapped_column(
        Enum(KYCStatus, name="kyc_status_enum", create_constraint=True),
        default=KYCStatus.PENDING,
        server_default=KYCStatus.PENDING.value,
    )
    trust_score: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    trust_tier: Mapped[TrustTier] = mapped_column(
        Enum(TrustTier, name="trust_tier_enum", create_constraint=True),
        default=TrustTier.NEW,
        server_default=TrustTier.NEW.value,
    )

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_2fa_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    documents: Mapped[list["UserDocument"]] = relationship(
        "UserDocument", back_populates="user", cascade="all, delete-orphan", lazy="selectin"
    )


class UserDocument(Base, TimestampMixin):
    __tablename__ = "user_documents"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_type: Mapped[DocumentType] = mapped_column(
        Enum(DocumentType, name="document_type_enum", create_constraint=True), nullable=False
    )
    s3_key: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus, name="document_status_enum", create_constraint=True),
        default=DocumentStatus.PENDING,
        server_default=DocumentStatus.PENDING.value,
    )

    user: Mapped["User"] = relationship("User", back_populates="documents")
