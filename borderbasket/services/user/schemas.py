from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from services.user.models import DocumentStatus, DocumentType, KYCStatus, TrustTier


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=255)
    phone: str | None = Field(None, max_length=20)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class UserResponse(BaseModel):
    id: UUID
    email: str
    phone: str | None
    full_name: str
    date_of_birth: date | None
    country: str | None
    profile_photo_key: str | None
    kyc_status: KYCStatus
    trust_score: int
    trust_tier: TrustTier
    is_active: bool
    is_2fa_enabled: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=255)
    date_of_birth: date | None = None
    country: str | None = Field(None, max_length=100)


class TrustFactor(BaseModel):
    factor: str
    points: int
    achieved: bool


class TrustScoreResponse(BaseModel):
    user_id: UUID
    trust_score: int
    trust_tier: TrustTier
    factors: list[TrustFactor]


class KYCStatusResponse(BaseModel):
    user_id: UUID
    kyc_status: KYCStatus
    documents: list["DocumentResponse"]


class DocumentResponse(BaseModel):
    id: UUID
    document_type: DocumentType
    status: DocumentStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class Setup2FAResponse(BaseModel):
    secret: str
    provisioning_uri: str


class Verify2FARequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=6)
